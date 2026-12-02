# Smart Attendance System Using Face Recognition

A complete, beginner-friendly **1st-year undergraduate mini-project** for classroom attendance using the teacher's **built-in browser webcam** (`navigator.mediaDevices.getUserMedia`), **OpenCV** local face detection & recognition, **FastAPI + SQLite**, and a clean **light-theme React** dashboard.

---

## 1. Default Teacher Login Credentials

When the backend starts for the first time, it seeds one default teacher account in SQLite (configured in `backend/.env.example`):

- **Email:** `teacher@college.edu`
- **Password:** `teachpass123`

> Change `SECRET_KEY` and teacher credentials inside `backend/.env` before sharing or demonstrating on a shared network.

---

## 2. Project Folder Structure

```text
smart-attendance-system/
├── README.md
├── .gitignore
├── backend/
│   ├── main.py              # FastAPI startup, restricted CORS, router registration
│   ├── database.py          # SQLite connection, PRAGMA foreign_keys=ON, SessionLocal
│   ├── models.py            # 5 SQLAlchemy tables (users, students, biometric_enrollments, attendance_sessions, attendance_records)
│   ├── schemas.py           # Pydantic input validation and safe response schemas
│   ├── face_service.py      # OpenCV Haar Cascade detection + HOG/LBP/patch matching
│   ├── report_service.py    # Real SQLite analytics + CSV/PDF export + filename sanitization
│   ├── routes/
│   │   ├── auth.py          # Login (bcrypt + HMAC token) and Settings API
│   │   ├── students.py      # Student CRUD, attendance history, enroll-face, delete biometrics
│   │   ├── sessions.py      # Session lifecycle (scheduled -> active -> completed) & recognize-frame
│   │   ├── attendance.py    # Confirm & save attendance, filter records, manual override
│   │   └── reports.py       # Summary analytics, CSV export, PDF export
│   ├── tests/
│   │   └── test_api.py      # Automated pytest suite
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── index.html
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── main.jsx
        ├── App.jsx
        ├── index.css        # Light academic theme (#F8FAFC / #FFFFFF / #0F766E)
        ├── api.js           # Clean fetch() wrappers and file download helper
        ├── components/
        │   ├── Sidebar.jsx
        │   ├── Navbar.jsx
        │   ├── WebcamCapture.jsx  # Built-in browser camera with live status badges & track.stop()
        │   └── EnrollModal.jsx    # Consent checkbox + 3-5 frame capture + Delete Biometric Data
        └── pages/
            ├── Login.jsx
            ├── Dashboard.jsx
            ├── Students.jsx
            ├── Sessions.jsx
            ├── LiveCapture.jsx
            ├── Records.jsx
            ├── Reports.jsx
            └── Settings.jsx
```

---

## 3. Computer Vision Setup Status & Fallback

- **Active Local Face Model:** Uses **`opencv-python-headless` (`>=4.10,<5.0`), `numpy`, and `pillow`** with OpenCV's official **YuNet** (`face_detection_yunet_2023mar.onnx`) and **SFace** (`face_recognition_sface_2021dec.onnx`) models stored locally in `backend/cv_models/` — avoiding `dlib` C++ compilation issues on student laptops.
- **How Recognition Works (`backend/face_service.py`):**
  1. **YuNet (`cv2.FaceDetectorYN`)** detects faces and 5 facial landmarks (eyes, nose, mouth corners) in captured browser JPEG frames.
  2. **SFace (`cv2.FaceRecognizerSF`)** aligns each detected face via `alignCrop()` (making matching resilient to camera distance, slight head tilts, lighting, and left/right angles) and extracts a normalized 128-dimensional identity vector.
  3. Cosine similarity compares the live face **strictly against enrolled students in that session's class and section**, returning `Matched`, `Needs Review`, or `Unrecognized`.
- **Demo Simulation Mode (Explicitly Labeled):** Available as an optional toggle on the **Settings** page (`FACE_RECOGNITION_MODE=demo`) for laptops without a working webcam during presentations. It displays a visible warning banner and never silently fakes matches in default `opencv` mode.

---

## 4. Local Setup & Run Instructions

### Prerequisites
- Python **3.10+** (verified on Python 3.13)
- Node.js **18+** and `npm`

### Step 1: Start the Python Backend (FastAPI)

```bash
cd backend
cp .env.example .env          # Optional: customize credentials and thresholds
python3 -m venv .venv
source .venv/bin/activate     # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

- API base URL: `http://localhost:8000`
- Automatic Swagger docs: `http://localhost:8000/docs`

### Step 2: Start the React Frontend (Vite)

Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

- Frontend URL: `http://localhost:5173`
- Allow browser webcam permission when clicking **Start Camera** during Face Enrollment or Live Capture.

---

## 5. Running Verification Tests & Production Build

### Backend Automated Tests (`pytest`)
```bash
cd backend
.venv/bin/pytest -v
```
Tests verify health check, teacher login (`bcrypt`), student CRUD, duplicate ID/roll-number prevention, consent-checked face enrollment, corrupted/blank frame rejection, immediate biometric deletion, session lifecycle, duplicate active session blocking, roster-bounded face matching, teacher confirmation, duplicate attendance blocking, manual overrides, `<75%` low-attendance reporting, CSV/PDF exports, and path-traversal filename sanitization.

### Frontend Build Check
```bash
cd frontend
npm run build
```

---

## 6. Implemented vs. Out-of-Scope Features

### Implemented
- Built-in device camera capture in browser (`navigator.mediaDevices.getUserMedia` + offscreen `<canvas>` + immediate `track.stop()`).
- Real-time camera status badges (`Camera Off`, `Requesting Permission`, `Live`, `Permission Denied`, `Camera Disconnected`, `Browser Not Supported`).
- Teacher login with `bcrypt` password hashing and HMAC-signed session tokens.
- Student CRUD, search/filtering, and individual attendance history modal.
- Consent-first face enrollment (3–5 frames, single-face verification per frame, one-click **Delete Biometric Data**, never exposes `embedding_blob`).
- Session lifecycle (`scheduled` -> `active` -> `completed`), duplicate active session blocking, and auto-marking remaining students `absent` on close.
- Teacher-reviewed live recognition (`Matched` / `Needs Review` / `Unrecognized`) with manual **Confirm & Save Attendance** and duplicate prevention.
- Real SQLite dashboard metrics, filterable Attendance Records with manual status edits, Reports (daily/session/class/student with `<75%` warnings), and CSV/PDF downloads.

### Intentionally Excluded (Per Project Scope)
- External CCTV, IP camera, RTSP stream, or multi-camera server capture.
- Backend `cv2.VideoCapture(0)` hardware locks or silent automatic attendance saving without teacher verification.
- Heavy enterprise state managers (Redux), Alembic migration pipelines, or C++-dependent libraries like `dlib`.

---

## 7. Plain-English Module Walkthrough (For Project Viva)

1. **`backend/database.py` & `backend/models.py`**: Connects FastAPI to a single SQLite file (`attendance.db`) with foreign keys enabled and defines our 5 tables (`users`, `students`, `biometric_enrollments`, `attendance_sessions`, `attendance_records`).
2. **`backend/schemas.py`**: Uses Pydantic models to check that incoming requests (student details, dates, thresholds) are valid before touching the database, and guarantees `embedding_blob` is never sent to the frontend.
3. **`backend/routes/auth.py`**: Handles teacher login by checking the `bcrypt` password hash, issues a signed bearer token, and exposes system health/recognition settings.
4. **`backend/routes/students.py`**: Manages student records, checks duplicate Student IDs and class/section roll numbers, stores consent-verified face embeddings, and deletes `biometric_enrollments` rows immediately on request.
5. **`backend/face_service.py`**: Decodes base64 JPEG frames captured by the browser, validates against corrupted or empty images, detects faces using OpenCV Haar Cascades, and compares embeddings strictly against enrolled students of the active session's class and section.
6. **`backend/routes/sessions.py` & `backend/routes/attendance.py`**: Controls session start/close rules, returns preview recognition results (`Matched`, `Needs Review`, `Unrecognized`) without saving automatically, saves attendance only on explicit teacher confirmation, and prevents duplicate attendance entries.
7. **`backend/report_service.py` & `backend/routes/reports.py`**: Calculates live percentages directly from SQLite tables, flags students below `75%`, and generates downloadable CSV and PDF files with sanitized filenames.
8. **`frontend/src/components/WebcamCapture.jsx` & `EnrollModal.jsx`**: Requests browser webcam access safely, shows live permission/disconnect badges, captures JPEG frames via an offscreen `<canvas>`, and calls `track.stop()` whenever the camera stops or the modal closes so the webcam light turns off cleanly.
