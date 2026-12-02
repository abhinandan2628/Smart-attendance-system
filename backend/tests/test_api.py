"""
tests/test_api.py - Automated pytest verification suite for the backend API.

Uses a temporary isolated SQLite database per test session so tests never
overwrite real student or attendance data.
"""

import base64
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

# Add backend/ to Python path so imports match `uvicorn main:app`
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# Configure isolated test environment BEFORE importing app modules
TEST_DB_PATH = BACKEND_DIR / "test_attendance.db"
TEST_SETTINGS_PATH = BACKEND_DIR / "test_settings_state.json"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["SETTINGS_STATE_PATH"] = str(TEST_SETTINGS_PATH)
os.environ["SECRET_KEY"] = "pytest-ephemeral-signing-key-only"
os.environ["DEFAULT_TEACHER_EMAIL"] = "teacher@college.edu"
os.environ["DEFAULT_TEACHER_PASSWORD"] = "teachpass123"
os.environ["DEFAULT_TEACHER_NAME"] = "Prof. Test Teacher"

from database import Base, SessionLocal, engine  # noqa: E402
from main import app  # noqa: E402
from models import BiometricEnrollment  # noqa: E402


def make_synthetic_face_b64(
    variant: int = 1, dx: int = 0, dy: int = 0, brightness: int = 0, seed: int = 42
) -> str:
    """
    Generate a shaded frontal face JPEG (base64) that triggers OpenCV's YuNet
    detector and exercises real 5-landmark SFace alignment & matching.
    """
    y, x = np.ogrid[:280, :280]
    cx, cy = 140 + dx, 140 + dy
    if variant == 1:
        dist = np.sqrt(((x - cx) / 68.0) ** 2 + ((y - cy) / 88.0) ** 2)
        bg = np.array([220, 225, 230], dtype=np.float32)
        skin_tone = np.array([150, 175, 215], dtype=np.float32)
        eye_y, eye_dx, nose_w, mouth_y = cy - 16, 26, 7, cy + 46
        hair_val = np.array([30, 30, 35], dtype=np.float32)
    else:
        dist = np.sqrt(((x - cx) / 76.0) ** 2 + ((y - cy) / 78.0) ** 2)
        bg = np.array([200, 210, 200], dtype=np.float32)
        skin_tone = np.array([105, 130, 170], dtype=np.float32)
        eye_y, eye_dx, nose_w, mouth_y = cy - 8, 34, 11, cy + 40
        hair_val = np.array([50, 75, 120], dtype=np.float32)

    img = np.broadcast_to(bg, (280, 280, 3)).copy()
    head_mask = dist <= 1.0
    shade = np.clip(1.0 - 0.32 * (dist**1.5), 0.45, 1.0)[..., None]
    img[head_mask] = (skin_tone * shade)[head_mask]

    hair = (((x - cx) / 74.0) ** 2 + ((y - (cy - 58)) / 42.0) ** 2) <= 1.0
    img[hair & (y < cy - (35 if variant == 1 else 20))] = hair_val

    for sx in (-eye_dx, eye_dx):
        socket = np.exp(-(((x - (cx + sx)) ** 2) / (2 * 12**2) + ((y - eye_y) ** 2) / (2 * 7**2)))
        iris = np.exp(-(((x - (cx + sx)) ** 2) / (2 * 4**2) + ((y - eye_y) ** 2) / (2 * 4**2)))
        brow = np.exp(-(((x - (cx + sx)) ** 2) / (2 * 16**2) + ((y - (eye_y - 14)) ** 2) / (2 * (3 if variant == 1 else 6) ** 2)))
        img -= (75 * socket + 60 * iris + (55 if variant == 1 else 80) * brow)[..., None]

    nose_bridge = np.exp(-(((x - cx) ** 2) / (2 * nose_w**2) + ((y - (cy + 2)) ** 2) / (2 * 18**2)))
    nose_shadow = np.exp(-(((x - cx) ** 2) / (2 * (nose_w + 6) ** 2) + ((y - (cy + 23)) ** 2) / (2 * 4**2)))
    img += (35 * nose_bridge - 45 * nose_shadow)[..., None]

    mouth = np.exp(
        -(((x - cx) ** 2) / (2 * (18 if variant == 1 else 26) ** 2) + ((y - mouth_y) ** 2) / (2 * 5**2))
    )
    img -= (65 * mouth)[..., None]

    if variant == 2:
        beard = (((x - cx) / 62.0) ** 2 + ((y - (cy + 58)) / 36.0) ** 2) <= 1.0
        img[beard & head_mask] -= 55

    rng = np.random.default_rng(seed + variant)
    img += rng.normal(0, 2.5, img.shape) + brightness
    bgr = np.clip(img, 10, 250).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", bgr)
    assert ok
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def make_blank_image_b64() -> str:
    """Create a plain white JPEG with no faces."""
    img = np.full((240, 240, 3), 240, dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


@pytest.fixture(scope="module")
def client():
    """Provide a FastAPI TestClient backed by a fresh test SQLite file."""
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()
    if TEST_SETTINGS_PATH.exists():
        TEST_SETTINGS_PATH.unlink()

    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client

    engine.dispose()
    for path in (
        TEST_DB_PATH,
        Path(f"{TEST_DB_PATH}-wal"),
        Path(f"{TEST_DB_PATH}-shm"),
        TEST_SETTINGS_PATH,
    ):
        if path.exists():
            path.unlink()


@pytest.fixture(scope="module")
def auth_headers(client):
    """Log in as the seeded teacher and return Authorization headers."""
    resp = client.post(
        "/api/auth/login",
        json={"email": "teacher@college.edu", "password": "teachpass123"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_authentication(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["opencv_ready"] is True

    # Protected route requires token
    unauth = client.get("/api/students")
    assert unauth.status_code == 401

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "teacher@college.edu", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    # Valid login succeeds
    good_login = client.post(
        "/api/auth/login",
        json={"email": "teacher@college.edu", "password": "teachpass123"},
    )
    assert good_login.status_code == 200
    assert good_login.json()["user"]["email"] == "teacher@college.edu"


def test_student_crud_and_duplicate_prevention(client, auth_headers):
    # Create first student
    r1 = client.post(
        "/api/students",
        headers=auth_headers,
        json={
            "student_id": "STU001",
            "roll_number": "101",
            "full_name": "Aarav Verma",
            "class_name": "B.Tech CSE",
            "section": "A",
            "email": "aarav@college.edu",
        },
    )
    assert r1.status_code == 201
    s1 = r1.json()
    assert s1["student_id"] == "STU001"
    assert "embedding_blob" not in s1

    # Duplicate student_id must fail with 409
    dup_id = client.post(
        "/api/students",
        headers=auth_headers,
        json={
            "student_id": "STU001",
            "roll_number": "102",
            "full_name": "Duplicate ID",
            "class_name": "B.Tech CSE",
            "section": "A",
        },
    )
    assert dup_id.status_code == 409

    # Duplicate roll_number in same class & section must fail with 409
    dup_roll = client.post(
        "/api/students",
        headers=auth_headers,
        json={
            "student_id": "STU002",
            "roll_number": "101",
            "full_name": "Duplicate Roll",
            "class_name": "B.Tech CSE",
            "section": "A",
        },
    )
    assert dup_roll.status_code == 409

    # Create second student in same class/section and third student in another section
    r2 = client.post(
        "/api/students",
        headers=auth_headers,
        json={
            "student_id": "STU002",
            "roll_number": "102",
            "full_name": "Diya Nair",
            "class_name": "B.Tech CSE",
            "section": "A",
        },
    )
    assert r2.status_code == 201

    r3 = client.post(
        "/api/students",
        headers=auth_headers,
        json={
            "student_id": "STU003",
            "roll_number": "101",
            "full_name": "Rohan Patel",
            "class_name": "B.Tech CSE",
            "section": "B",
        },
    )
    assert r3.status_code == 201

    # Update second student name
    upd = client.put(
        f"/api/students/{r2.json()['id']}",
        headers=auth_headers,
        json={"full_name": "Diya K. Nair"},
    )
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "Diya K. Nair"

    # Search filter check + case-insensitive class filter check
    listed = client.get("/api/students?search=Aarav", headers=auth_headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["student_id"] == "STU001"

    ci_listed = client.get(
        "/api/students?class_name=b.tech%20cse&section=a", headers=auth_headers
    )
    assert ci_listed.status_code == 200
    assert len(ci_listed.json()) == 2


def test_biometric_enrollment_and_deletion(client, auth_headers):
    students = client.get("/api/students", headers=auth_headers).json()
    aarav = next(s for s in students if s["student_id"] == "STU001")
    rohan = next(s for s in students if s["student_id"] == "STU003")

    valid_frames = [
        make_synthetic_face_b64(1, 0, 0, 0, 11),
        make_synthetic_face_b64(1, 3, -2, 8, 12),
        make_synthetic_face_b64(1, -3, 2, -6, 13),
    ]

    # Consent checkbox unchecked must fail
    no_consent = client.post(
        f"/api/students/{aarav['id']}/enroll-face",
        headers=auth_headers,
        json={"consent_given": False, "frames": valid_frames},
    )
    assert no_consent.status_code == 400

    # Corrupted frame must fail cleanly
    corrupted = client.post(
        f"/api/students/{aarav['id']}/enroll-face",
        headers=auth_headers,
        json={"consent_given": True, "frames": ["not-valid-base64", valid_frames[1], valid_frames[2]]},
    )
    assert corrupted.status_code == 400

    # Blank frame (no face) must fail cleanly
    blank = client.post(
        f"/api/students/{aarav['id']}/enroll-face",
        headers=auth_headers,
        json={"consent_given": True, "frames": [make_blank_image_b64(), valid_frames[1], valid_frames[2]]},
    )
    assert blank.status_code == 400

    # Valid enrollment with pose_labels succeeds
    ok_enroll = client.post(
        f"/api/students/{aarav['id']}/enroll-face",
        headers=auth_headers,
        json={
            "consent_given": True,
            "frames": valid_frames,
            "pose_labels": ["Front Face", "Left Side Face", "Right Side Face"],
        },
    )
    assert ok_enroll.status_code == 200
    data = ok_enroll.json()
    assert data["sample_count"] == 3
    assert data["student"]["is_enrolled"] is True
    assert data["student"]["consent_given"] is True
    assert "embedding_blob" not in data["student"]

    # Enroll and then delete Rohan's biometric data immediately
    rohan_frames = [
        make_synthetic_face_b64(2, 0, 0, 0, 21),
        make_synthetic_face_b64(2, 2, 2, 5, 22),
        make_synthetic_face_b64(2, -2, -2, -5, 23),
    ]
    assert (
        client.post(
            f"/api/students/{rohan['id']}/enroll-face",
            headers=auth_headers,
            json={"consent_given": True, "frames": rohan_frames},
        ).status_code
        == 200
    )
    del_bio = client.delete(
        f"/api/students/{rohan['id']}/biometrics", headers=auth_headers
    )
    assert del_bio.status_code == 200
    assert del_bio.json()["student"]["is_enrolled"] is False

    # Verify DB biometric_enrollments row was truly removed
    db = SessionLocal()
    try:
        rohan_bio = (
            db.query(BiometricEnrollment)
            .filter(BiometricEnrollment.student_id == rohan["id"])
            .first()
        )
        assert rohan_bio is None
    finally:
        db.close()


def test_session_lifecycle_recognition_confirmation_and_reports(client, auth_headers):
    students = client.get("/api/students", headers=auth_headers).json()
    aarav = next(s for s in students if s["student_id"] == "STU001")
    diya = next(s for s in students if s["student_id"] == "STU002")

    # Create and start session for B.Tech CSE - A
    sess_resp = client.post(
        "/api/sessions",
        headers=auth_headers,
        json={
            "class_name": "B.Tech CSE",
            "section": "A",
            "subject": "Python Programming",
            "session_date": "2026-12-02",
        },
    )
    assert sess_resp.status_code == 201
    session_id = sess_resp.json()["id"]
    assert sess_resp.json()["status"] == "scheduled"

    start_resp = client.patch(f"/api/sessions/{session_id}/start", headers=auth_headers)
    assert start_resp.status_code == 200
    assert start_resp.json()["status"] == "active"

    # Duplicate active session for same class/section/subject/date must be blocked
    dup_sess = client.post(
        "/api/sessions",
        headers=auth_headers,
        json={
            "class_name": "B.Tech CSE",
            "section": "A",
            "subject": "Python Programming",
            "session_date": "2026-12-02",
            "start_immediately": True,
        },
    )
    assert dup_sess.status_code == 409

    # Corrupted frame rejected cleanly
    bad_frame = client.post(
        f"/api/sessions/{session_id}/recognize-frame",
        headers=auth_headers,
        json={"image_base64": "invalid-image-bytes"},
    )
    assert bad_frame.status_code == 400

    # Live recognition on Aarav's face -> Matched, and NOT saved to DB yet
    probe_aarav = make_synthetic_face_b64(1, 2, 1, 10, 88)
    rec_resp = client.post(
        f"/api/sessions/{session_id}/recognize-frame",
        headers=auth_headers,
        json={"image_base64": probe_aarav},
    )
    assert rec_resp.status_code == 200
    rec_data = rec_resp.json()
    assert rec_data["faces_detected"] == 1
    assert rec_data["results"][0]["match_status"] == "Matched"
    assert rec_data["results"][0]["student_id"] == "STU001"

    # Verify attendance is NOT saved automatically before teacher clicks confirm
    pre_records = client.get(
        f"/api/attendance?session_id={session_id}", headers=auth_headers
    ).json()
    assert len(pre_records) == 0

    # Different person (variant 2) must NOT falsely match Aarav
    probe_other = make_synthetic_face_b64(2, 0, 0, 0, 99)
    other_resp = client.post(
        f"/api/sessions/{session_id}/recognize-frame",
        headers=auth_headers,
        json={"image_base64": probe_other},
    )
    assert other_resp.status_code == 200
    assert other_resp.json()["results"][0]["match_status"] != "Matched"

    # Teacher confirms attendance for Aarav
    confirm_resp = client.post(
        f"/api/sessions/{session_id}/confirm-attendance",
        headers=auth_headers,
        json={
            "records": [
                {
                    "student_id": aarav["id"],
                    "status": "present",
                    "verification_method": "face_recognition",
                    "confidence_score": rec_data["results"][0]["confidence_score"],
                }
            ]
        },
    )
    assert confirm_resp.status_code == 201
    assert len(confirm_resp.json()) == 1

    # Duplicate attendance confirmation in the same session must be blocked (409)
    dup_confirm = client.post(
        f"/api/sessions/{session_id}/confirm-attendance",
        headers=auth_headers,
        json={"records": [{"student_id": aarav["id"], "status": "present"}]},
    )
    assert dup_confirm.status_code == 409

    # Close session -> marks unrecorded student (Diya) as absent & locks session
    close_resp = client.patch(f"/api/sessions/{session_id}/close", headers=auth_headers)
    assert close_resp.status_code == 200
    closed = close_resp.json()
    assert closed["status"] == "completed"
    assert closed["present_count"] == 1
    assert closed["absent_count"] == 1

    # Verify Diya's attendance history and low-attendance (<75%) summary flag
    diya_hist = client.get(
        f"/api/students/{diya['id']}/attendance", headers=auth_headers
    )
    assert diya_hist.status_code == 200
    assert diya_hist.json()["absent_count"] == 1
    assert diya_hist.json()["attendance_percentage"] == 0.0

    # Manual override on Diya's record works
    diya_rec_id = diya_hist.json()["records"][0]["record_id"]
    override_resp = client.patch(
        f"/api/attendance/{diya_rec_id}",
        headers=auth_headers,
        json={"status": "present", "notes": "Verified late entry"},
    )
    assert override_resp.status_code == 200
    assert override_resp.json()["status"] == "present"
    assert override_resp.json()["verification_method"] == "manual_override"

    # Flip Diya back to absent to test low-attendance flag in summary
    client.patch(
        f"/api/attendance/{diya_rec_id}",
        headers=auth_headers,
        json={"status": "absent"},
    )

    summary_resp = client.get("/api/reports/summary", headers=auth_headers)
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["overview"]["total_enrolled_students"] == 1
    assert summary["overview"]["total_sessions_conducted"] == 1
    diya_summary = next(
        item for item in summary["student_summary"] if item["student_id"] == "STU002"
    )
    assert diya_summary["low_attendance"] is True

    # CSV and PDF exports work and sanitize path traversal filenames
    csv_resp = client.get(
        "/api/reports/export/csv?filename=../../etc/passwd", headers=auth_headers
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "Aarav Verma" in csv_resp.text
    assert ".." not in csv_resp.headers["content-disposition"]
    assert 'filename="passwd.csv"' in csv_resp.headers["content-disposition"]

    pdf_resp = client.get(
        "/api/reports/export/pdf?filename=../secret/report_2026", headers=auth_headers
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")
    assert 'filename="report_2026.pdf"' in pdf_resp.headers["content-disposition"]


def test_roster_isolation_demo_mode_and_cascade_delete(client, auth_headers):
    # Enroll Rohan (Section B) with variant 2 face
    students = client.get("/api/students", headers=auth_headers).json()
    rohan = next(s for s in students if s["student_id"] == "STU003")
    rohan_frames = [
        make_synthetic_face_b64(2, 0, 0, 0, 31),
        make_synthetic_face_b64(2, 2, -2, 6, 32),
        make_synthetic_face_b64(2, -2, 2, -6, 33),
    ]
    assert (
        client.post(
            f"/api/students/{rohan['id']}/enroll-face",
            headers=auth_headers,
            json={"consent_given": True, "frames": rohan_frames},
        ).status_code
        == 200
    )

    # Start a brand new active session in Section A (Data Structures)
    sec_a_sess = client.post(
        "/api/sessions",
        headers=auth_headers,
        json={
            "class_name": "B.Tech CSE",
            "section": "A",
            "subject": "Data Structures",
            "session_date": "2026-12-03",
            "start_immediately": True,
        },
    )
    assert sec_a_sess.status_code == 201
    sec_a_id = sec_a_sess.json()["id"]

    # Scanning Rohan's face inside Section A must NEVER match Rohan from Section B
    probe_rohan = make_synthetic_face_b64(2, 1, 0, 0, 77)
    iso_resp = client.post(
        f"/api/sessions/{sec_a_id}/recognize-frame",
        headers=auth_headers,
        json={"image_base64": probe_rohan},
    )
    assert iso_resp.status_code == 200
    for item in iso_resp.json()["results"]:
        assert item["student_id"] != "STU003"

    # Toggle Demo Simulation Mode in Settings, test preview, and restore OpenCV mode
    demo_on = client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"face_recognition_mode": "demo"},
    )
    assert demo_on.status_code == 200
    assert demo_on.json()["face_recognition_mode"] == "demo"

    demo_scan = client.post(
        f"/api/sessions/{sec_a_id}/recognize-frame",
        headers=auth_headers,
        json={"demo_simulate": True},
    )
    assert demo_scan.status_code == 200
    assert demo_scan.json()["mode"] == "demo"
    assert demo_scan.json()["results"][0]["verification_method"] == "demo_simulation"

    demo_off = client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"face_recognition_mode": "opencv"},
    )
    assert demo_off.status_code == 200
    assert demo_off.json()["face_recognition_mode"] == "opencv"

    # Delete Rohan and verify cascade deletes biometric enrollment cleanly
    del_resp = client.delete(f"/api/students/{rohan['id']}", headers=auth_headers)
    assert del_resp.status_code == 200

    db = SessionLocal()
    try:
        assert (
            db.query(BiometricEnrollment)
            .filter(BiometricEnrollment.student_id == rohan["id"])
            .first()
            is None
        )
    finally:
        db.close()

    # Verify settings persistence reloads saved thresholds from disk
    upd_settings = client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"match_threshold": 0.55, "review_threshold": 0.38},
    )
    assert upd_settings.status_code == 200
    import face_service

    reloaded_cfg = face_service.FaceServiceConfig()
    assert reloaded_cfg.match_threshold == 0.55
    assert reloaded_cfg.review_threshold == 0.38

    # Verify SQLite persistence survives engine disposal & fresh session read
    engine.dispose()
    fresh_db = SessionLocal()
    try:
        assert fresh_db.query(BiometricEnrollment).count() >= 1
    finally:
        fresh_db.close()


def test_idempotency_and_accurate_timekeeping(client, auth_headers):
    # Health check exposes explicit UTC Z timestamp and local calendar date
    health = client.get("/api/health").json()
    assert health["server_time_utc"].endswith("Z")
    assert len(health["server_local_date"]) == 10

    # Invalid calendar date (e.g. Feb 30) must be rejected cleanly
    bad_date = client.post(
        "/api/sessions",
        headers=auth_headers,
        json={
            "class_name": "B.Tech CSE",
            "section": "A",
            "subject": "Algorithms",
            "session_date": "2026-02-30",
        },
    )
    assert bad_date.status_code == 422

    # Idempotent session creation with Idempotency-Key
    idem_headers = {**auth_headers, "Idempotency-Key": "idem-sess-create-001"}
    sess_payload = {
        "class_name": "B.Tech CSE",
        "section": "A",
        "subject": "Operating Systems",
        "session_date": "2026-12-04",
        "start_immediately": True,
    }
    first_create = client.post("/api/sessions", headers=idem_headers, json=sess_payload)
    assert first_create.status_code == 201
    created_data = first_create.json()
    assert created_data["created_at"].endswith("Z")
    assert created_data["started_at"].endswith("Z")

    # Retrying with same Idempotency-Key & same payload replays exact original response
    retry_create = client.post("/api/sessions", headers=idem_headers, json=sess_payload)
    assert retry_create.status_code == 201
    assert retry_create.headers.get("x-idempotent-replay") == "true"
    assert retry_create.json()["id"] == created_data["id"]
    assert retry_create.json()["session_code"] == created_data["session_code"]

    # Reusing the same Idempotency-Key with a different payload must return 409
    mismatch_create = client.post(
        "/api/sessions",
        headers=idem_headers,
        json={**sess_payload, "subject": "Computer Networks"},
    )
    assert mismatch_create.status_code == 409

    # Idempotent attendance confirmation retry succeeds without 409 duplicate error
    students = client.get("/api/students", headers=auth_headers).json()
    aarav = next(s for s in students if s["student_id"] == "STU001")
    confirm_headers = {**auth_headers, "Idempotency-Key": "idem-confirm-001"}
    confirm_payload = {
        "records": [
            {
                "student_id": aarav["id"],
                "status": "present",
                "verification_method": "face_recognition",
                "confidence_score": 0.91,
            }
        ]
    }
    c1 = client.post(
        f"/api/sessions/{created_data['id']}/confirm-attendance",
        headers=confirm_headers,
        json=confirm_payload,
    )
    assert c1.status_code == 201
    first_marked_at = c1.json()[0]["marked_at"]
    assert first_marked_at.endswith("Z")

    c2 = client.post(
        f"/api/sessions/{created_data['id']}/confirm-attendance",
        headers=confirm_headers,
        json=confirm_payload,
    )
    assert c2.status_code == 201
    assert c2.headers.get("x-idempotent-replay") == "true"
    assert c2.json()[0]["id"] == c1.json()[0]["id"]

    # No-op PATCH /api/attendance/{id} preserves original marked_at timestamp
    rec_id = c1.json()[0]["id"]
    noop_patch = client.patch(
        f"/api/attendance/{rec_id}",
        headers=auth_headers,
        json={"status": "present"},
    )
    assert noop_patch.status_code == 200
    assert noop_patch.json()["marked_at"] == first_marked_at

    # Idempotent close session retry
    close_headers = {**auth_headers, "Idempotency-Key": "idem-close-001"}
    cl1 = client.patch(
        f"/api/sessions/{created_data['id']}/close", headers=close_headers
    )
    assert cl1.status_code == 200
    assert cl1.json()["closed_at"].endswith("Z")
    assert cl1.json()["closed_at"] >= cl1.json()["started_at"]

    cl2 = client.patch(
        f"/api/sessions/{created_data['id']}/close", headers=close_headers
    )
    assert cl2.status_code == 200
    assert cl2.headers.get("x-idempotent-replay") == "true"
    assert cl2.json()["closed_at"] == cl1.json()["closed_at"]

    # Unified deployment checks: built frontend serves on /, unknown /api/* returns 404
    spa_resp = client.get("/")
    assert spa_resp.status_code == 200
    assert "Smart Attendance System" in spa_resp.text

    missing_api = client.get("/api/does-not-exist")
    assert missing_api.status_code == 404
