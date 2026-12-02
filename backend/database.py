"""
database.py - SQLite database connection and SQLAlchemy session setup.

This file connects FastAPI to a single local SQLite file (`attendance.db`)
and provides a `get_db()` dependency that opens and closes a database
session cleanly for every API request.
"""

import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent

# Load environment variables from backend/.env if present
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

_DEFAULT_DB_PATH = BACKEND_DIR / "attendance.db"
_raw_db_url = os.getenv("DATABASE_URL", "").strip()
if not _raw_db_url:
    DATABASE_URL = f"sqlite:///{_DEFAULT_DB_PATH}"
elif _raw_db_url.startswith("sqlite:///./"):
    # Resolve relative sqlite:///./file.db reliably inside backend/ regardless of cwd
    rel_name = _raw_db_url.replace("sqlite:///./", "", 1)
    DATABASE_URL = f"sqlite:///{BACKEND_DIR / rel_name}"
else:
    DATABASE_URL = _raw_db_url

# Ensure parent directory exists for SQLite file paths (e.g. /data/attendance.db in cloud)
if DATABASE_URL.startswith("sqlite:///") and not DATABASE_URL.startswith("sqlite:///:memory:"):
    _db_file = Path(DATABASE_URL.replace("sqlite:///", "", 1))
    _db_file.parent.mkdir(parents=True, exist_ok=True)

# `check_same_thread=False` is required for SQLite when used with FastAPI
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)


# Ensure SQLite enforces FOREIGN KEY constraints and durable WAL persistence
@event.listens_for(engine, "connect")
def enable_sqlite_pragmas(dbapi_connection, _connection_record):
    if DATABASE_URL.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# All database table classes in models.py inherit from this Base
Base = declarative_base()


def get_db():
    """FastAPI dependency that yields a SQLAlchemy database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
