"""
schemas.py - Pydantic request and response models for input validation and clean JSON responses.

Important privacy rule: `BiometricEnrollment.embedding_blob` is NEVER included
in any response schema so raw face vectors never leave the backend.
"""

from datetime import datetime, timezone
from typing import Annotated, List, Literal, Optional
from pydantic import BaseModel, Field, PlainSerializer, field_validator


def _serialize_utc(dt: datetime) -> str:
    """Always emit ISO-8601 UTC with trailing 'Z' so browsers convert to local time accurately."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat().replace("+00:00", "Z")


UTCDatetime = Annotated[
    datetime, PlainSerializer(_serialize_utc, return_type=str, when_used="json")
]


# ---------------------------------------------------------------------------
# Auth & Settings Schemas
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=150)
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(BaseModel):
    id: int
    full_name: str
    email: str
    created_at: UTCDatetime

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class SystemSettingsOut(BaseModel):
    face_recognition_mode: Literal["opencv", "demo"]
    match_threshold: float
    review_threshold: float
    min_gap_threshold: float
    opencv_available: bool
    opencv_version: str
    backend_status: str
    privacy_notice: str


class SystemSettingsUpdate(BaseModel):
    face_recognition_mode: Optional[Literal["opencv", "demo"]] = None
    match_threshold: Optional[float] = Field(default=None, ge=0.25, le=0.98)
    review_threshold: Optional[float] = Field(default=None, ge=0.15, le=0.95)


# ---------------------------------------------------------------------------
# Student & Biometric Enrollment Schemas
# ---------------------------------------------------------------------------

class StudentBase(BaseModel):
    student_id: str = Field(..., min_length=2, max_length=40, examples=["STU001"])
    roll_number: str = Field(..., min_length=1, max_length=40, examples=["101"])
    full_name: str = Field(..., min_length=2, max_length=120)
    class_name: str = Field(..., min_length=1, max_length=60, examples=["B.Tech CSE"])
    section: str = Field(..., min_length=1, max_length=20, examples=["A"])
    email: Optional[str] = Field(default=None, max_length=150)

    @field_validator("student_id", "roll_number", "full_name", "class_name", "section")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class StudentCreate(StudentBase):
    pass


class StudentUpdate(BaseModel):
    student_id: Optional[str] = Field(default=None, min_length=2, max_length=40)
    roll_number: Optional[str] = Field(default=None, min_length=1, max_length=40)
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    class_name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    section: Optional[str] = Field(default=None, min_length=1, max_length=20)
    email: Optional[str] = Field(default=None, max_length=150)

    @field_validator("student_id", "roll_number", "full_name", "class_name", "section")
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned


class StudentOut(BaseModel):
    id: int
    student_id: str
    roll_number: str
    full_name: str
    class_name: str
    section: str
    email: Optional[str] = None
    consent_given: bool
    consent_timestamp: Optional[UTCDatetime] = None
    is_enrolled: bool
    sample_count: int = 0
    enrollment_model: Optional[str] = None
    enrolled_at: Optional[UTCDatetime] = None
    created_at: UTCDatetime

    model_config = {"from_attributes": True}


class EnrollFaceRequest(BaseModel):
    consent_given: bool
    frames: List[str] = Field(..., min_length=3, max_length=5)
    pose_labels: Optional[List[str]] = None


class EnrollFaceResponse(BaseModel):
    message: str
    student: StudentOut
    sample_count: int


class StudentAttendanceHistoryItem(BaseModel):
    record_id: int
    session_id: int
    session_code: str
    subject: str
    session_date: str
    class_name: str
    section: str
    status: Literal["present", "absent"]
    verification_method: str
    confidence_score: Optional[float] = None
    marked_at: UTCDatetime
    notes: Optional[str] = None


class StudentAttendanceHistoryResponse(BaseModel):
    student: StudentOut
    total_sessions: int
    present_count: int
    absent_count: int
    attendance_percentage: float
    records: List[StudentAttendanceHistoryItem]


# ---------------------------------------------------------------------------
# Attendance Session & Recognition Schemas
# ---------------------------------------------------------------------------

class SessionCreate(BaseModel):
    class_name: str = Field(..., min_length=1, max_length=60)
    section: str = Field(..., min_length=1, max_length=20)
    subject: str = Field(..., min_length=1, max_length=120)
    session_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    session_code: Optional[str] = Field(default=None, max_length=50)
    start_immediately: bool = False

    @field_validator("session_date")
    @classmethod
    def validate_calendar_date(cls, value: str) -> str:
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("Invalid calendar date. Expected YYYY-MM-DD.") from exc
        return value

    @field_validator("class_name", "section", "subject")
    @classmethod
    def strip_session_fields(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty.")
        return cleaned


class SessionOut(BaseModel):
    id: int
    session_code: str
    class_name: str
    section: str
    subject: str
    session_date: str
    status: Literal["scheduled", "active", "completed"]
    started_at: Optional[UTCDatetime] = None
    closed_at: Optional[UTCDatetime] = None
    created_by: Optional[int] = None
    created_at: UTCDatetime
    total_students: int = 0
    enrolled_students: int = 0
    present_count: int = 0
    absent_count: int = 0

    model_config = {"from_attributes": True}


class RecognizeFrameRequest(BaseModel):
    image_base64: Optional[str] = None
    demo_simulate: bool = False


class RecognizedFaceItem(BaseModel):
    face_index: int
    bbox: Optional[List[int]] = None
    match_status: Literal["Matched", "Needs Review", "Unrecognized"]
    student_db_id: Optional[int] = None
    student_id: Optional[str] = None
    roll_number: Optional[str] = None
    full_name: Optional[str] = None
    confidence_score: float = 0.0
    already_marked: bool = False
    existing_status: Optional[str] = None
    reason: str
    verification_method: str


class RecognizeFrameResponse(BaseModel):
    session_id: int
    mode: str
    faces_detected: int
    enrolled_roster_count: int
    results: List[RecognizedFaceItem]
    message: str


# ---------------------------------------------------------------------------
# Attendance Confirmation, Records & Reports Schemas
# ---------------------------------------------------------------------------

class AttendanceConfirmItem(BaseModel):
    student_id: int  # Integer primary key from students.id
    status: Literal["present", "absent"] = "present"
    verification_method: str = Field(default="face_recognition", max_length=40)
    confidence_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    notes: Optional[str] = Field(default=None, max_length=500)


class ConfirmAttendanceRequest(BaseModel):
    records: List[AttendanceConfirmItem] = Field(..., min_length=1)


class AttendanceRecordOut(BaseModel):
    id: int
    session_id: int
    session_code: str
    class_name: str
    section: str
    subject: str
    session_date: str
    student_db_id: int
    student_code: str
    roll_number: str
    student_name: str
    status: Literal["present", "absent"]
    verification_method: str
    confidence_score: Optional[float] = None
    marked_at: UTCDatetime
    notes: Optional[str] = None


class AttendanceRecordUpdate(BaseModel):
    status: Literal["present", "absent"]
    notes: Optional[str] = Field(default=None, max_length=500)


class DashboardOverview(BaseModel):
    total_students: int
    total_enrolled_students: int
    total_sessions_conducted: int
    active_sessions_count: int
    today_attendance_percentage: float
    latest_session_present_count: int
    latest_session_total_count: int
    latest_session_label: Optional[str] = None


class DailySummaryItem(BaseModel):
    date: str
    sessions_count: int
    present_count: int
    absent_count: int
    total_marked: int
    attendance_percentage: float


class SessionSummaryItem(BaseModel):
    session_id: int
    session_code: str
    session_date: str
    class_name: str
    section: str
    subject: str
    status: str
    present_count: int
    absent_count: int
    total_marked: int
    attendance_percentage: float


class ClassSummaryItem(BaseModel):
    class_name: str
    section: str
    total_students: int
    enrolled_students: int
    sessions_count: int
    present_count: int
    absent_count: int
    attendance_percentage: float


class StudentSummaryItem(BaseModel):
    student_db_id: int
    student_id: str
    roll_number: str
    full_name: str
    class_name: str
    section: str
    is_enrolled: bool
    total_marked: int
    present_count: int
    absent_count: int
    attendance_percentage: float
    low_attendance: bool


class ReportsSummaryResponse(BaseModel):
    overview: DashboardOverview
    recent_sessions: List[SessionOut]
    daily_summary: List[DailySummaryItem]
    session_summary: List[SessionSummaryItem]
    class_summary: List[ClassSummaryItem]
    student_summary: List[StudentSummaryItem]
