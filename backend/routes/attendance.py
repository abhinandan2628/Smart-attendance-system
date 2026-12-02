"""
routes/attendance.py - Teacher-confirmed attendance saving, filtering, and manual edits.

Attendance is NEVER saved automatically during camera scanning. It is saved
only when the teacher clicks Confirm & Save Attendance, and duplicate marking
for the same student within the same session is blocked.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from database import get_db
from idempotency import check_idempotency, save_idempotency
from models import AttendanceRecord, AttendanceSession, Student, User, utc_now
from routes.auth import get_current_teacher
from schemas import (
    AttendanceRecordOut,
    AttendanceRecordUpdate,
    ConfirmAttendanceRequest,
)

router = APIRouter(tags=["Attendance"])


def _to_record_out(
    rec: AttendanceRecord, sess: AttendanceSession, student: Student
) -> AttendanceRecordOut:
    return AttendanceRecordOut(
        id=rec.id,
        session_id=sess.id,
        session_code=sess.session_code,
        class_name=sess.class_name,
        section=sess.section,
        subject=sess.subject,
        session_date=sess.session_date,
        student_db_id=student.id,
        student_code=student.student_id,
        roll_number=student.roll_number,
        student_name=student.full_name,
        status=rec.status,
        verification_method=rec.verification_method,
        confidence_score=rec.confidence_score,
        marked_at=rec.marked_at,
        notes=rec.notes,
    )


@router.post(
    "/api/sessions/{session_id}/confirm-attendance",
    response_model=List[AttendanceRecordOut],
    status_code=status.HTTP_201_CREATED,
)
def confirm_attendance(
    session_id: int,
    payload: ConfirmAttendanceRequest,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_teacher: User = Depends(get_current_teacher),
):
    """Save teacher-verified attendance records for an active session."""
    replay = check_idempotency(
        db, idempotency_key, request.method, request.url.path, current_teacher.id, payload
    )
    if replay is not None:
        return replay

    session_obj = (
        db.query(AttendanceSession).filter(AttendanceSession.id == session_id).first()
    )
    if not session_obj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    if session_obj.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Attendance can only be confirmed while the session is active.",
        )

    # Check for duplicate student IDs inside the same request payload
    seen_ids = set()
    for item in payload.records:
        if item.student_id in seen_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Duplicate student entry found in submitted attendance list.",
            )
        seen_ids.add(item.student_id)

    students = db.query(Student).filter(Student.id.in_(list(seen_ids))).all()
    student_map = {s.id: s for s in students}

    # Verify every student exists and belongs to this session's class & section
    for item in payload.records:
        student = student_map.get(item.student_id)
        if not student:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Student record id={item.student_id} does not exist.",
            )
        if (
            student.class_name.lower() != session_obj.class_name.lower()
            or student.section.lower() != session_obj.section.lower()
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"{student.full_name} ({student.student_id}) belongs to "
                    f"{student.class_name}-{student.section}, not "
                    f"{session_obj.class_name}-{session_obj.section}."
                ),
            )

    # Prevent duplicate attendance marking for students already recorded in this session
    existing_rows = (
        db.query(AttendanceRecord)
        .filter(
            AttendanceRecord.session_id == session_obj.id,
            AttendanceRecord.student_id.in_(list(seen_ids)),
        )
        .all()
    )
    if existing_rows:
        first_dup = existing_rows[0]
        dup_student = student_map[first_dup.student_id]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Duplicate attendance prevented: {dup_student.full_name} "
                f"({dup_student.student_id}) is already marked {first_dup.status} "
                "in this session. Edit in Attendance Records if a change is needed."
            ),
        )

    now = utc_now()
    created_records: List[AttendanceRecord] = []
    for item in payload.records:
        rec = AttendanceRecord(
            session_id=session_obj.id,
            student_id=item.student_id,
            status=item.status,
            verification_method=item.verification_method,
            confidence_score=item.confidence_score,
            marked_at=now,
            notes=item.notes,
        )
        db.add(rec)
        created_records.append(rec)

    db.commit()
    for rec in created_records:
        db.refresh(rec)

    result = [
        _to_record_out(rec, session_obj, student_map[rec.student_id])
        for rec in created_records
    ]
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


@router.get("/api/attendance", response_model=List[AttendanceRecordOut])
def list_attendance_records(
    date: Optional[str] = Query(default=None),
    class_name: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    session_id: Optional[int] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """Fetch attendance records filtered by date, class, section, session, status, or text."""
    query = (
        db.query(AttendanceRecord, AttendanceSession, Student)
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)
        .join(Student, AttendanceRecord.student_id == Student.id)
    )

    if date and date.strip():
        query = query.filter(AttendanceSession.session_date == date.strip())
    if class_name and class_name.strip():
        query = query.filter(
            func.lower(AttendanceSession.class_name) == class_name.strip().lower()
        )
    if section and section.strip():
        query = query.filter(
            func.lower(AttendanceSession.section) == section.strip().lower()
        )
    if session_id is not None:
        query = query.filter(AttendanceRecord.session_id == session_id)
    if status_filter and status_filter.strip():
        query = query.filter(AttendanceRecord.status == status_filter.strip().lower())
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Student.full_name.ilike(term),
                Student.student_id.ilike(term),
                Student.roll_number.ilike(term),
                AttendanceSession.session_code.ilike(term),
                AttendanceSession.subject.ilike(term),
            )
        )

    rows = query.order_by(
        AttendanceSession.session_date.desc(), AttendanceRecord.marked_at.desc()
    ).all()
    return [_to_record_out(rec, sess, student) for rec, sess, student in rows]


@router.patch("/api/attendance/{record_id}", response_model=AttendanceRecordOut)
def update_attendance_record(
    record_id: int,
    payload: AttendanceRecordUpdate,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_teacher: User = Depends(get_current_teacher),
):
    """Allow a teacher to manually update a student's attendance status or notes."""
    replay = check_idempotency(
        db, idempotency_key, request.method, request.url.path, current_teacher.id, payload
    )
    if replay is not None:
        return replay

    row = (
        db.query(AttendanceRecord, AttendanceSession, Student)
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)
        .join(Student, AttendanceRecord.student_id == Student.id)
        .filter(AttendanceRecord.id == record_id)
        .first()
    )
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Attendance record not found."
        )

    rec, sess, student = row
    cleaned_notes = (
        payload.notes.strip() or None if payload.notes is not None else rec.notes
    )
    # Preserve original marked_at timestamp when repeating the exact same state
    if rec.status != payload.status or rec.notes != cleaned_notes:
        rec.status = payload.status
        rec.notes = cleaned_notes
        rec.verification_method = "manual_override"
        rec.marked_at = utc_now()
        db.commit()
        db.refresh(rec)

    result = _to_record_out(rec, sess, student)
    save_idempotency(
        db,
        idempotency_key,
        request.method,
        request.url.path,
        current_teacher.id,
        payload,
        status.HTTP_200_OK,
        result,
    )
    return result
