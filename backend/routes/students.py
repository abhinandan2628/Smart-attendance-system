"""
routes/students.py - Student CRUD, attendance history, and consent-first face enrollment.

Privacy protection: raw face vectors (`embedding_blob`) are never serialized
or returned in any API response, and biometric data can be deleted in one click.
"""

import json
from typing import List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

import face_service
from database import get_db
from idempotency import check_idempotency, save_idempotency
from models import AttendanceRecord, AttendanceSession, BiometricEnrollment, Student, User, utc_now
from routes.auth import get_current_teacher
from schemas import (
    EnrollFaceRequest,
    EnrollFaceResponse,
    StudentAttendanceHistoryItem,
    StudentAttendanceHistoryResponse,
    StudentCreate,
    StudentOut,
    StudentUpdate,
)

router = APIRouter(prefix="/api/students", tags=["Students & Biometrics"])


def _to_student_out(student: Student) -> StudentOut:
    """Serialize Student ORM model to StudentOut without exposing embedding_blob."""
    enrollment = student.biometric_enrollment
    model_name = None
    if enrollment and enrollment.embedding_blob:
        try:
            meta = json.loads(enrollment.embedding_blob.decode("utf-8"))
            model_name = meta.get("model")
        except Exception:
            model_name = None

    return StudentOut(
        id=student.id,
        student_id=student.student_id,
        roll_number=student.roll_number,
        full_name=student.full_name,
        class_name=student.class_name,
        section=student.section,
        email=student.email,
        consent_given=student.consent_given,
        consent_timestamp=student.consent_timestamp,
        is_enrolled=student.is_enrolled,
        sample_count=enrollment.sample_count if enrollment else 0,
        enrollment_model=model_name,
        enrolled_at=enrollment.enrolled_at if enrollment else None,
        created_at=student.created_at,
    )


def _check_student_uniqueness(
    db: Session,
    student_id: str,
    class_name: str,
    section: str,
    roll_number: str,
    exclude_id: Optional[int] = None,
) -> None:
    """Enforce unique student_id and unique (class_name, section, roll_number)."""
    id_query = db.query(Student).filter(
        func.lower(Student.student_id) == student_id.lower()
    )
    if exclude_id is not None:
        id_query = id_query.filter(Student.id != exclude_id)
    if id_query.first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A student with Student ID '{student_id}' already exists.",
        )

    roll_query = db.query(Student).filter(
        func.lower(Student.class_name) == class_name.lower(),
        func.lower(Student.section) == section.lower(),
        func.lower(Student.roll_number) == roll_number.lower(),
    )
    if exclude_id is not None:
        roll_query = roll_query.filter(Student.id != exclude_id)
    if roll_query.first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Roll number '{roll_number}' is already assigned in "
                f"{class_name} - Section {section}."
            ),
        )


@router.get("", response_model=List[StudentOut])
def list_students(
    search: Optional[str] = Query(default=None),
    class_name: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    is_enrolled: Optional[bool] = Query(default=None),
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """List students with optional search and class/section/enrollment filters."""
    query = db.query(Student)

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Student.student_id.ilike(term),
                Student.roll_number.ilike(term),
                Student.full_name.ilike(term),
                Student.email.ilike(term),
            )
        )

    if class_name and class_name.strip():
        query = query.filter(
            func.lower(Student.class_name) == class_name.strip().lower()
        )
    if section and section.strip():
        query = query.filter(
            func.lower(Student.section) == section.strip().lower()
        )
    if is_enrolled is not None:
        query = query.filter(Student.is_enrolled == is_enrolled)

    students = query.order_by(
        Student.class_name.asc(),
        Student.section.asc(),
        Student.roll_number.asc(),
    ).all()
    return [_to_student_out(s) for s in students]


@router.post("", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
def create_student(
    payload: StudentCreate,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_teacher: User = Depends(get_current_teacher),
):
    """Register a new student after checking duplicate Student ID and Roll Number."""
    replay = check_idempotency(
        db, idempotency_key, request.method, request.url.path, current_teacher.id, payload
    )
    if replay is not None:
        return replay

    _check_student_uniqueness(
        db=db,
        student_id=payload.student_id,
        class_name=payload.class_name,
        section=payload.section,
        roll_number=payload.roll_number,
    )

    student = Student(
        student_id=payload.student_id,
        roll_number=payload.roll_number,
        full_name=payload.full_name,
        class_name=payload.class_name,
        section=payload.section,
        email=payload.email,
    )
    db.add(student)
    db.commit()
    db.refresh(student)
    result = _to_student_out(student)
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


@router.put("/{student_db_id}", response_model=StudentOut)
def update_student(
    student_db_id: int,
    payload: StudentUpdate,
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """Update student profile fields while preserving unique constraints."""
    student = db.query(Student).filter(Student.id == student_db_id).first()
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    new_student_id = payload.student_id or student.student_id
    new_roll = payload.roll_number or student.roll_number
    new_class = payload.class_name or student.class_name
    new_section = payload.section or student.section

    _check_student_uniqueness(
        db=db,
        student_id=new_student_id,
        class_name=new_class,
        section=new_section,
        roll_number=new_roll,
        exclude_id=student.id,
    )

    student.student_id = new_student_id
    student.roll_number = new_roll
    student.class_name = new_class
    student.section = new_section
    if payload.full_name is not None:
        student.full_name = payload.full_name
    if payload.email is not None:
        student.email = payload.email.strip() or None

    db.commit()
    db.refresh(student)
    return _to_student_out(student)


@router.delete("/{student_db_id}")
def delete_student(
    student_db_id: int,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_teacher: User = Depends(get_current_teacher),
):
    """Delete a student and cascade-remove all biometric and attendance records."""
    replay = check_idempotency(
        db, idempotency_key, request.method, request.url.path, current_teacher.id
    )
    if replay is not None:
        return replay

    student = db.query(Student).filter(Student.id == student_db_id).first()
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    student_name = student.full_name
    db.delete(student)
    db.commit()
    result = {"message": f"Student '{student_name}' and associated biometric records deleted."}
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


@router.get("/{student_db_id}/attendance", response_model=StudentAttendanceHistoryResponse)
def get_student_attendance_history(
    student_db_id: int,
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """Return full attendance history and summary percentage for a single student."""
    student = db.query(Student).filter(Student.id == student_db_id).first()
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    rows = (
        db.query(AttendanceRecord, AttendanceSession)
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)
        .filter(AttendanceRecord.student_id == student.id)
        .order_by(AttendanceSession.session_date.desc(), AttendanceRecord.marked_at.desc())
        .all()
    )

    present_count = sum(1 for rec, _ in rows if rec.status == "present")
    absent_count = sum(1 for rec, _ in rows if rec.status == "absent")
    total_sessions = len(rows)
    percentage = round((present_count / total_sessions) * 100.0, 1) if total_sessions else 0.0

    items = [
        StudentAttendanceHistoryItem(
            record_id=rec.id,
            session_id=sess.id,
            session_code=sess.session_code,
            subject=sess.subject,
            session_date=sess.session_date,
            class_name=sess.class_name,
            section=sess.section,
            status=rec.status,
            verification_method=rec.verification_method,
            confidence_score=rec.confidence_score,
            marked_at=rec.marked_at,
            notes=rec.notes,
        )
        for rec, sess in rows
    ]

    return StudentAttendanceHistoryResponse(
        student=_to_student_out(student),
        total_sessions=total_sessions,
        present_count=present_count,
        absent_count=absent_count,
        attendance_percentage=percentage,
        records=items,
    )


@router.post("/{student_db_id}/enroll-face", response_model=EnrollFaceResponse)
def enroll_student_face(
    student_db_id: int,
    payload: EnrollFaceRequest,
    request: Request,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_teacher: User = Depends(get_current_teacher),
):
    """
    Enroll a student's face after verifying explicit consent and confirming
    that each of the 3-5 captured frames contains exactly one clear face.
    """
    replay = check_idempotency(
        db, idempotency_key, request.method, request.url.path, current_teacher.id, payload
    )
    if replay is not None:
        return replay

    student = db.query(Student).filter(Student.id == student_db_id).first()
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    if not payload.consent_given:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit student consent must be confirmed before capturing facial data.",
        )

    try:
        embedding_blob, sample_count = face_service.build_enrollment_embedding(
            payload.frames, pose_labels=payload.pose_labels
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    now = utc_now()
    existing_bio = (
        db.query(BiometricEnrollment)
        .filter(BiometricEnrollment.student_id == student.id)
        .first()
    )
    if existing_bio:
        existing_bio.embedding_blob = embedding_blob
        existing_bio.sample_count = sample_count
        existing_bio.enrolled_at = now
    else:
        db.add(
            BiometricEnrollment(
                student_id=student.id,
                embedding_blob=embedding_blob,
                sample_count=sample_count,
                enrolled_at=now,
            )
        )

    student.consent_given = True
    student.consent_timestamp = now
    student.is_enrolled = True
    db.commit()
    db.refresh(student)

    result = EnrollFaceResponse(
        message=f"Successfully enrolled {student.full_name} using {sample_count} face frames.",
        student=_to_student_out(student),
        sample_count=sample_count,
    )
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


@router.delete("/{student_db_id}/biometrics")
def delete_student_biometrics(
    student_db_id: int,
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """Immediately delete a student's stored facial embedding and reset enrollment status."""
    student = db.query(Student).filter(Student.id == student_db_id).first()
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found.")

    bio = (
        db.query(BiometricEnrollment)
        .filter(BiometricEnrollment.student_id == student.id)
        .first()
    )
    if bio:
        db.delete(bio)

    student.is_enrolled = False
    student.consent_given = False
    student.consent_timestamp = None
    db.commit()
    db.refresh(student)

    return {
        "message": f"Biometric data permanently deleted for {student.full_name}.",
        "student": _to_student_out(student),
    }
