"""
routes/sessions.py - Attendance session lifecycle and live frame recognition.

Key design guarantees:
1. Prevents duplicate active sessions for the same class/section/subject/date.
2. Matches detected faces ONLY against enrolled students of that session's
   class and section (never guesses outside the class roster).
3. Recognition returns a preview list for teacher verification and NEVER
   writes attendance rows automatically.
4. Closing a session marks remaining unrecorded roster students as absent
   and locks the session as `completed`.
"""

import secrets
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

import face_service
from database import get_db
from idempotency import check_idempotency, save_idempotency
from models import AttendanceRecord, AttendanceSession, BiometricEnrollment, Student, User, utc_now
from report_service import build_session_out
from routes.auth import get_current_teacher
from schemas import (
    RecognizeFrameRequest,
    RecognizeFrameResponse,
    RecognizedFaceItem,
    SessionCreate,
    SessionOut,
)

router = APIRouter(prefix="/api/sessions", tags=["Sessions & Recognition"])


def _generate_session_code(db: Session, session_date: str) -> str:
    """Create a readable unique code like SES-20261202-A1B2."""
    compact_date = session_date.replace("-", "")
    for _ in range(10):
        suffix = secrets.token_hex(2).upper()
        code = f"SES-{compact_date}-{suffix}"
        if not db.query(AttendanceSession).filter(AttendanceSession.session_code == code).first():
            return code
    return f"SES-{compact_date}-{secrets.token_hex(4).upper()}"


def _ensure_no_duplicate_active_session(
    db: Session,
    class_name: str,
    section: str,
    subject: str,
    session_date: str,
    exclude_session_id: Optional[int] = None,
) -> None:
    """Block duplicate active sessions for the same class, section, subject, and date."""
    query = db.query(AttendanceSession).filter(
        AttendanceSession.status == "active",
        func.lower(AttendanceSession.class_name) == class_name.lower(),
        func.lower(AttendanceSession.section) == section.lower(),
        func.lower(AttendanceSession.subject) == subject.lower(),
        AttendanceSession.session_date == session_date,
    )
    if exclude_session_id is not None:
        query = query.filter(AttendanceSession.id != exclude_session_id)

    conflict = query.first()
    if conflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"An active session ({conflict.session_code}) already exists for "
                f"{class_name} - {section} ({subject}) on {session_date}. "
                "Please close it before starting another."
            ),
        )


@router.get("", response_model=List[SessionOut])
def list_sessions(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    class_name: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    session_date: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """List attendance sessions ordered newest first with live student counts."""
    query = db.query(AttendanceSession)
    if status_filter and status_filter.strip():
        query = query.filter(AttendanceSession.status == status_filter.strip())
    if class_name and class_name.strip():
        query = query.filter(
            func.lower(AttendanceSession.class_name) == class_name.strip().lower()
        )
    if section and section.strip():
        query = query.filter(
            func.lower(AttendanceSession.section) == section.strip().lower()
        )
    if session_date and session_date.strip():
        query = query.filter(AttendanceSession.session_date == session_date.strip())

    sessions = query.order_by(
        AttendanceSession.session_date.desc(), AttendanceSession.id.desc()
    ).all()
    return [build_session_out(db, s) for s in sessions]


@router.post("", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreate,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_teacher: User = Depends(get_current_teacher),
):
    """Create a scheduled session, or start it immediately if requested."""
    replay = check_idempotency(
        db, idempotency_key, request.method, request.url.path, current_teacher.id, payload
    )
    if replay is not None:
        return replay

    session_code = (
        payload.session_code.strip()
        if payload.session_code and payload.session_code.strip()
        else _generate_session_code(db, payload.session_date)
    )
    if db.query(AttendanceSession).filter(AttendanceSession.session_code == session_code).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Session code '{session_code}' already exists.",
        )

    session_status = "scheduled"
    started_at = None
    if payload.start_immediately:
        _ensure_no_duplicate_active_session(
            db,
            payload.class_name,
            payload.section,
            payload.subject,
            payload.session_date,
        )
        session_status = "active"
        started_at = utc_now()

    session_obj = AttendanceSession(
        session_code=session_code,
        class_name=payload.class_name,
        section=payload.section,
        subject=payload.subject,
        session_date=payload.session_date,
        status=session_status,
        started_at=started_at,
        created_by=current_teacher.id,
    )
    db.add(session_obj)
    db.commit()
    db.refresh(session_obj)
    result = build_session_out(db, session_obj)
    save_idempotency(
        db,
        idempotency_key,
        request.method,
        request.url.path,
        current_teacher.id,
        payload,
        status.HTTP_201_CREATED,
        result,
    )
    return result


@router.patch("/{session_id}/start", response_model=SessionOut)
def start_session(
    session_id: int,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_teacher: User = Depends(get_current_teacher),
):
    """Transition a scheduled session to active after checking for active duplicates."""
    replay = check_idempotency(
        db, idempotency_key, request.method, request.url.path, current_teacher.id
    )
    if replay is not None:
        return replay

    session_obj = (
        db.query(AttendanceSession).filter(AttendanceSession.id == session_id).first()
    )
    if not session_obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    if session_obj.status == "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This session is already active.",
        )
    if session_obj.status == "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Completed sessions cannot be restarted.",
        )

    _ensure_no_duplicate_active_session(
        db,
        session_obj.class_name,
        session_obj.section,
        session_obj.subject,
        session_obj.session_date,
        exclude_session_id=session_obj.id,
    )

    session_obj.status = "active"
    session_obj.started_at = utc_now()
    db.commit()
    db.refresh(session_obj)
    result = build_session_out(db, session_obj)
    save_idempotency(
        db,
        idempotency_key,
        request.method,
        request.url.path,
        current_teacher.id,
        None,
        status.HTTP_200_OK,
        result,
    )
    return result


@router.patch("/{session_id}/close", response_model=SessionOut)
def close_session(
    session_id: int,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_teacher: User = Depends(get_current_teacher),
):
    """
    Close an active session: mark all remaining unrecorded students in that
    session's class and section as `absent`, and lock the session as `completed`.
    """
    replay = check_idempotency(
        db, idempotency_key, request.method, request.url.path, current_teacher.id
    )
    if replay is not None:
        return replay

    session_obj = (
        db.query(AttendanceSession).filter(AttendanceSession.id == session_id).first()
    )
    if not session_obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    if session_obj.status == "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Session is already closed and completed.",
        )
    if session_obj.status == "scheduled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Start the session before closing it.",
        )

    roster_students = (
        db.query(Student)
        .filter(
            func.lower(Student.class_name) == session_obj.class_name.lower(),
            func.lower(Student.section) == session_obj.section.lower(),
        )
        .all()
    )
    existing_records = (
        db.query(AttendanceRecord)
        .filter(AttendanceRecord.session_id == session_obj.id)
        .all()
    )
    recorded_student_ids = {rec.student_id for rec in existing_records}

    now = utc_now()
    if session_obj.started_at and now < session_obj.started_at:
        now = session_obj.started_at
    for student in roster_students:
        if student.id not in recorded_student_ids:
            db.add(
                AttendanceRecord(
                    session_id=session_obj.id,
                    student_id=student.id,
                    status="absent",
                    verification_method="auto_close",
                    confidence_score=None,
                    marked_at=now,
                    notes="Automatically marked absent when teacher closed session.",
                )
            )

    session_obj.status = "completed"
    session_obj.closed_at = now
    db.commit()
    db.refresh(session_obj)
    result = build_session_out(db, session_obj)
    save_idempotency(
        db,
        idempotency_key,
        request.method,
        request.url.path,
        current_teacher.id,
        None,
        status.HTTP_200_OK,
        result,
    )
    return result


@router.post("/{session_id}/recognize-frame", response_model=RecognizeFrameResponse)
def recognize_frame(
    session_id: int,
    payload: RecognizeFrameRequest,
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """
    Analyze a captured browser frame against ONLY the enrolled students in
    this session's class & section. Returns Matched / Needs Review / Unrecognized
    for teacher review without saving anything to the database yet.
    """
    session_obj = (
        db.query(AttendanceSession).filter(AttendanceSession.id == session_id).first()
    )
    if not session_obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    if session_obj.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Live recognition is only allowed while the session is active.",
        )

    # Fetch enrolled students strictly matching this session's class & section
    roster_rows = (
        db.query(Student, BiometricEnrollment)
        .join(BiometricEnrollment, BiometricEnrollment.student_id == Student.id)
        .filter(
            func.lower(Student.class_name) == session_obj.class_name.lower(),
            func.lower(Student.section) == session_obj.section.lower(),
            Student.is_enrolled.is_(True),
        )
        .all()
    )

    enrolled_roster = [
        {
            "id": student.id,
            "student_id": student.student_id,
            "roll_number": student.roll_number,
            "full_name": student.full_name,
            "embedding_blob": bio.embedding_blob,
        }
        for student, bio in roster_rows
    ]

    existing_records = (
        db.query(AttendanceRecord)
        .filter(AttendanceRecord.session_id == session_obj.id)
        .all()
    )
    marked_map: Dict[int, str] = {rec.student_id: rec.status for rec in existing_records}

    # Explicit Demo Simulation Mode (only runs when enabled AND explicitly triggered)
    if face_service.config.face_recognition_mode == "demo" and payload.demo_simulate:
        unmarked_enrolled = [
            s for s in enrolled_roster if s["id"] not in marked_map
        ]
        demo_candidates = unmarked_enrolled[:2] if unmarked_enrolled else enrolled_roster[:2]

        if not demo_candidates:
            return RecognizeFrameResponse(
                session_id=session_obj.id,
                mode="demo",
                faces_detected=0,
                enrolled_roster_count=0,
                results=[],
                message=(
                    f"Demo Simulation Mode: No enrolled students found in "
                    f"{session_obj.class_name} - {session_obj.section}. "
                    "Enroll students first to preview simulated roster matching."
                ),
            )

        demo_results = [
            RecognizedFaceItem(
                face_index=idx,
                bbox=None,
                match_status="Needs Review",
                student_db_id=cand["id"],
                student_id=cand["student_id"],
                roll_number=cand["roll_number"],
                full_name=cand["full_name"],
                confidence_score=0.85,
                already_marked=cand["id"] in marked_map,
                existing_status=marked_map.get(cand["id"]),
                reason="Demo Simulation Mode: simulated roster preview (confirm manually).",
                verification_method="demo_simulation",
            )
            for idx, cand in enumerate(demo_candidates, start=1)
        ]
        return RecognizeFrameResponse(
            session_id=session_obj.id,
            mode="demo",
            faces_detected=len(demo_results),
            enrolled_roster_count=len(enrolled_roster),
            results=demo_results,
            message="Demo Simulation Mode active — simulated candidates shown for teacher review.",
        )

    # Real OpenCV webcam frame processing
    if not payload.image_base64:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No captured camera frame provided.",
        )

    try:
        image = face_service.decode_base64_image(payload.image_base64)
        detections = face_service.detect_faces_with_landmarks(image)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        ) from exc

    if not detections:
        return RecognizeFrameResponse(
            session_id=session_obj.id,
            mode="opencv",
            faces_detected=0,
            enrolled_roster_count=len(enrolled_roster),
            results=[],
            message=(
                "No face detected in frame. Ensure the student faces the camera "
                "with clear front lighting."
            ),
        )

    results: List[RecognizedFaceItem] = []
    for idx, (bbox, face_row) in enumerate(detections, start=1):
        embedding = face_service.extract_face_embedding(
            image, face_row, bbox, check_blur=False
        )
        match = face_service.match_face_against_roster(embedding, enrolled_roster)
        matched_student = match["student"]

        student_db_id = matched_student["id"] if matched_student else None
        already_marked = student_db_id in marked_map if student_db_id is not None else False

        results.append(
            RecognizedFaceItem(
                face_index=idx,
                bbox=bbox,
                match_status=match["match_status"],
                student_db_id=student_db_id,
                student_id=matched_student["student_id"] if matched_student else None,
                roll_number=matched_student["roll_number"] if matched_student else None,
                full_name=matched_student["full_name"] if matched_student else None,
                confidence_score=match["confidence_score"],
                already_marked=already_marked,
                existing_status=marked_map.get(student_db_id) if student_db_id else None,
                reason=match["reason"],
                verification_method="face_recognition",
            )
        )

    if len(enrolled_roster) == 0:
        other_groups = (
            db.query(Student.class_name, Student.section)
            .filter(Student.is_enrolled.is_(True))
            .distinct()
            .all()
        )
        hint = (
            " Enrolled students currently exist in: "
            + ", ".join(f"{c} - {s}" for c, s in other_groups)
            + "."
            if other_groups
            else " Enroll students on the Students page first."
        )
        msg = (
            f"Detected {len(detections)} face(s), but 0 students are enrolled in "
            f"{session_obj.class_name} - {session_obj.section}.{hint}"
        )
    else:
        msg = f"Analyzed {len(detections)} detected face(s) against {len(enrolled_roster)} enrolled student(s)."

    return RecognizeFrameResponse(
        session_id=session_obj.id,
        mode="opencv",
        faces_detected=len(detections),
        enrolled_roster_count=len(enrolled_roster),
        results=results,
        message=msg,
    )
