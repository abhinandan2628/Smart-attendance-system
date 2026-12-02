"""
main.py - FastAPI application entry point, restricted CORS, database startup, and routers.

Run locally with:
    uvicorn main:app --reload --port 8000
Interactive API docs are automatically available at http://localhost:8000/docs
"""

from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import face_service
import idempotency  # noqa: F401 - register idempotency_records table with Base
from database import Base, SessionLocal, engine
from routes import attendance, auth, reports, sessions, students

load_dotenv()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Create SQLite tables and seed the default teacher login on app startup."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        auth.seed_default_teacher(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Smart Attendance System Using Face Recognition",
    description="1st-Year Mini-Project API with Consent-First Biometrics & Teacher Review",
    version="1.0.0",
    lifespan=lifespan,
)

# Restrict CORS strictly to local frontend dev origins
raw_origins = os.getenv(
    "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
)
allowed_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    expose_headers=["Content-Disposition", "X-Idempotent-Replay"],
)

app.include_router(auth.router)
app.include_router(students.router)
app.include_router(sessions.router)
app.include_router(attendance.router)
app.include_router(reports.router)


@app.get("/api/health", tags=["Health"])
def health_check():
    """Verify the FastAPI server, OpenCV models, and server clock."""
    return {
        "status": "ok",
        "service": "Smart Attendance System API",
        "opencv_ready": face_service.is_opencv_ready(),
        "face_recognition_mode": face_service.config.face_recognition_mode,
        "server_time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "server_local_date": date.today().isoformat(),
    }


# Serve the built React frontend (frontend/dist) as a unified single-URL website
# in production deployments (Railway, Render, Docker) while keeping /api/* separate.
FRONTEND_DIST_DIR = (
    Path(__file__).resolve().parent.parent / "frontend" / "dist"
).resolve()

if (FRONTEND_DIST_DIR / "assets").is_dir():
    app.mount(
        "/assets",
        StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")),
        name="frontend-assets",
    )


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend_spa(full_path: str):
    """Serve built frontend static files or fallback to index.html for React Router."""
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found.")

    index_file = FRONTEND_DIST_DIR / "index.html"
    if not index_file.is_file():
        raise HTTPException(
            status_code=404,
            detail="Frontend build not found. Run `npm run build` in frontend/.",
        )

    if full_path:
        candidate = (FRONTEND_DIST_DIR / full_path).resolve()
        if candidate.is_relative_to(FRONTEND_DIST_DIR) and candidate.is_file():
            return FileResponse(candidate)

    return FileResponse(index_file)
