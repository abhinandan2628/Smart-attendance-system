"""
models.py - SQLAlchemy ORM models defining the 5 SQLite database tables.

Tables:
1. users                - Teacher accounts with bcrypt password hashes
2. students             - Student roster, consent status, and enrollment flag
3. biometric_enrollments- Stored face feature vectors (never exposed to frontend)
4. attendance_sessions  - Class sessions (scheduled -> active -> completed)
5. attendance_records   - One attendance row per (session, student)
"""

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp (naive UTC for simple SQLite storage)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(120), nullable=False)
    email = Column(String(150), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint(
            "class_name",
            "section",
            "roll_number",
            name="uq_student_class_section_roll",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(String(40), unique=True, nullable=False, index=True)
    roll_number = Column(String(40), nullable=False)
    full_name = Column(String(120), nullable=False)
    class_name = Column(String(60), nullable=False)
    section = Column(String(20), nullable=False)
    email = Column(String(150), nullable=True)
    consent_given = Column(Boolean, default=False, nullable=False)
    consent_timestamp = Column(DateTime, nullable=True)
    is_enrolled = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    biometric_enrollment = relationship(
        "BiometricEnrollment",
        back_populates="student",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    attendance_records = relationship(
        "AttendanceRecord",
        back_populates="student",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class BiometricEnrollment(Base):
    __tablename__ = "biometric_enrollments"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(
        Integer,
        ForeignKey("students.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    embedding_blob = Column(LargeBinary, nullable=False)
    sample_count = Column(Integer, nullable=False, default=0)
    enrolled_at = Column(DateTime, default=utc_now, nullable=False)

    student = relationship("Student", back_populates="biometric_enrollment")


class AttendanceSession(Base):
    __tablename__ = "attendance_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'active', 'completed')",
            name="ck_session_status",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    session_code = Column(String(50), unique=True, nullable=False, index=True)
    class_name = Column(String(60), nullable=False)
    section = Column(String(20), nullable=False)
    subject = Column(String(120), nullable=False)
    session_date = Column(String(20), nullable=False)
    status = Column(String(20), default="scheduled", nullable=False)
    started_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    creator = relationship("User")
    records = relationship(
        "AttendanceRecord",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "student_id",
            name="uq_session_student_attendance",
        ),
        CheckConstraint(
            "status IN ('present', 'absent')",
            name="ck_attendance_status",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer,
        ForeignKey("attendance_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    student_id = Column(
        Integer,
        ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
    )
    status = Column(String(20), nullable=False)
    verification_method = Column(String(40), nullable=False, default="face_recognition")
    confidence_score = Column(Float, nullable=True)
    marked_at = Column(DateTime, default=utc_now, nullable=False)
    notes = Column(Text, nullable=True)

    session = relationship("AttendanceSession", back_populates="records")
    student = relationship("Student", back_populates="attendance_records")
