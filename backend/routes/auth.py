"""
routes/auth.py - Teacher login, session token helpers, and system settings routes.

Uses `bcrypt` for password hashing and standard-library HMAC-SHA256 tokens so
1st-year students can trace authentication easily without complex frameworks.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Optional

import bcrypt
import cv2
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

import face_service
from database import get_db
from models import User
from schemas import (
    LoginRequest,
    LoginResponse,
    SystemSettingsOut,
    SystemSettingsUpdate,
    UserOut,
)

router = APIRouter(tags=["Auth & Settings"])


def _load_or_create_signing_secret() -> str:
    """
    Read SECRET_KEY from environment (.env). If missing, generate a random key
    once and save it to `backend/.local_secret` so teacher tokens remain valid
    across backend restarts without hardcoding secrets in source code.
    """
    env_secret = (os.getenv("SECRET_KEY") or "").strip()
    if env_secret:
        return env_secret

    secret_file = Path(__file__).resolve().parent.parent / ".local_secret"
    if secret_file.exists():
        stored = secret_file.read_text(encoding="utf-8").strip()
        if stored:
            return stored

    generated = secrets.token_urlsafe(32)
    secret_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(secret_file, 0o600)
    except OSError:
        pass
    return generated


_SECRET_KEY = _load_or_create_signing_secret()
TOKEN_TTL_SECONDS = 60 * 60 * 12  # 12 hours


def hash_password(plain_password: str) -> str:
    """Hash a password securely using bcrypt."""
    password_bytes = plain_password.encode("utf-8")[:72]
    return bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        password_bytes = plain_password.encode("utf-8")[:72]
        return bcrypt.checkpw(password_bytes, stored_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    """Create a simple HMAC-SHA256 signed bearer token containing user ID and expiry."""
    payload = {
        "sub": user.id,
        "email": user.email,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("ascii").rstrip("=")
    signature = hmac.new(
        _SECRET_KEY.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload_b64}.{signature}"


def decode_access_token(token: str) -> Optional[dict]:
    """Verify HMAC signature and expiry of a bearer token."""
    try:
        payload_b64, provided_sig = token.split(".", 1)
        expected_sig = hmac.new(
            _SECRET_KEY.encode("utf-8"),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(provided_sig, expected_sig):
            return None

        padding = "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64 + padding).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def get_current_teacher(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    """FastAPI dependency that validates the Bearer token and returns the logged-in teacher."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in first.",
        )

    token = authorization.split(" ", 1)[1].strip()
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid token. Please log in again.",
        )

    user = db.query(User).filter(User.id == int(payload["sub"])).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Teacher account not found.",
        )
    return user


def seed_default_teacher(db: Session) -> User:
    """
    Create one default teacher account from environment configuration if no
    users exist yet. Credentials are documented in `.env.example` and `README.md`.
    """
    existing = db.query(User).first()
    if existing:
        return existing

    full_name = os.getenv("DEFAULT_TEACHER_NAME", "Prof. Ananya Sharma").strip()
    email = os.getenv("DEFAULT_TEACHER_EMAIL", "teacher@college.edu").strip().lower()
    password = os.getenv("DEFAULT_TEACHER_PASSWORD", "teachpass123")

    teacher = User(
        full_name=full_name,
        email=email,
        password_hash=hash_password(password),
    )
    db.add(teacher)
    db.commit()
    db.refresh(teacher)
    return teacher


@router.post("/api/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """Authenticate a teacher using email and bcrypt-hashed password."""
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user)
    return LoginResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/api/auth/me", response_model=UserOut)
def get_me(current_teacher: User = Depends(get_current_teacher)):
    """Return the currently authenticated teacher profile."""
    return UserOut.model_validate(current_teacher)


@router.get("/api/settings", response_model=SystemSettingsOut)
def get_settings(_current_teacher: User = Depends(get_current_teacher)):
    """Return active face recognition mode, thresholds, and privacy policy notice."""
    return SystemSettingsOut(
        face_recognition_mode=face_service.config.face_recognition_mode,
        match_threshold=face_service.config.match_threshold,
        review_threshold=face_service.config.review_threshold,
        min_gap_threshold=face_service.config.min_gap_threshold,
        opencv_available=face_service.is_opencv_ready(),
        opencv_version=cv2.__version__,
        backend_status="healthy",
        privacy_notice=face_service.PRIVACY_NOTICE,
    )


@router.patch("/api/settings", response_model=SystemSettingsOut)
def update_settings(
    payload: SystemSettingsUpdate,
    _current_teacher: User = Depends(get_current_teacher),
):
    """Allow the teacher to toggle OpenCV vs Demo Simulation Mode and adjust thresholds."""
    new_match = (
        payload.match_threshold
        if payload.match_threshold is not None
        else face_service.config.match_threshold
    )
    new_review = (
        payload.review_threshold
        if payload.review_threshold is not None
        else face_service.config.review_threshold
    )
    if new_review >= new_match:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Review threshold must be lower than match threshold.",
        )

    if payload.face_recognition_mode is not None:
        if payload.face_recognition_mode == "opencv" and not face_service.is_opencv_ready():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OpenCV Haar Cascade model is unavailable on this machine.",
            )
        face_service.config.face_recognition_mode = payload.face_recognition_mode

    face_service.config.match_threshold = round(new_match, 2)
    face_service.config.review_threshold = round(new_review, 2)
    face_service.config.save()

    return SystemSettingsOut(
        face_recognition_mode=face_service.config.face_recognition_mode,
        match_threshold=face_service.config.match_threshold,
        review_threshold=face_service.config.review_threshold,
        min_gap_threshold=face_service.config.min_gap_threshold,
        opencv_available=face_service.is_opencv_ready(),
        opencv_version=cv2.__version__,
        backend_status="healthy",
        privacy_notice=face_service.PRIVACY_NOTICE,
    )
