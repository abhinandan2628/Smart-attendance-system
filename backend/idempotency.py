"""
idempotency.py - Lightweight SQLite-backed Idempotency-Key store.

Prevents duplicate writes when a client retries a POST/PATCH/DELETE request
after a network drop or accidental double-click:
- Same Idempotency-Key + same payload -> returns the saved JSON response.
- Same Idempotency-Key + different payload -> returns HTTP 409 Conflict.
"""

import hashlib
import json
from datetime import timedelta
from typing import Any, Optional

from fastapi import HTTPException, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import Column, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Session

from database import Base
from models import utc_now

IDEMPOTENCY_TTL_HOURS = 24


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            "method",
            "path",
            "user_id",
            name="uq_idempotency_scope",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    idempotency_key = Column(String(128), nullable=False, index=True)
    method = Column(String(10), nullable=False)
    path = Column(String(255), nullable=False)
    user_id = Column(Integer, nullable=False, default=0)
    request_hash = Column(String(64), nullable=False)
    status_code = Column(Integer, nullable=False)
    response_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)


def compute_request_hash(payload: Any) -> str:
    """Produce a stable SHA-256 hash of a Pydantic model or dict payload."""
    encoded = jsonable_encoder(payload) if payload is not None else None
    canonical = json.dumps(encoded, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def check_idempotency(
    db: Session,
    idempotency_key: Optional[str],
    method: str,
    path: str,
    user_id: int,
    payload: Any = None,
) -> Optional[JSONResponse]:
    """
    Look up a previous response for `idempotency_key`.
    Returns a cached JSONResponse if replayed with identical payload,
    raises HTTP 409 if reused with a different payload, or returns None if new.
    """
    if not idempotency_key or not idempotency_key.strip():
        return None

    clean_key = idempotency_key.strip()[:128]
    cutoff = utc_now() - timedelta(hours=IDEMPOTENCY_TTL_HOURS)
    existing = (
        db.query(IdempotencyRecord)
        .filter(
            IdempotencyRecord.idempotency_key == clean_key,
            IdempotencyRecord.method == method.upper(),
            IdempotencyRecord.path == path,
            IdempotencyRecord.user_id == user_id,
        )
        .first()
    )
    if not existing:
        return None

    if existing.created_at < cutoff:
        db.delete(existing)
        db.commit()
        return None

    req_hash = compute_request_hash(payload)
    if existing.request_hash != req_hash:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency-Key cannot be reused with a different request payload.",
        )

    return JSONResponse(
        status_code=existing.status_code,
        content=json.loads(existing.response_json),
        headers={"X-Idempotent-Replay": "true"},
    )


def save_idempotency(
    db: Session,
    idempotency_key: Optional[str],
    method: str,
    path: str,
    user_id: int,
    payload: Any,
    status_code: int,
    response_body: Any,
) -> None:
    """Persist a successful response so identical retries return the same result."""
    if not idempotency_key or not idempotency_key.strip():
        return

    clean_key = idempotency_key.strip()[:128]
    record = IdempotencyRecord(
        idempotency_key=clean_key,
        method=method.upper(),
        path=path,
        user_id=user_id,
        request_hash=compute_request_hash(payload),
        status_code=status_code,
        response_json=json.dumps(jsonable_encoder(response_body)),
        created_at=utc_now(),
    )
    db.add(record)
    db.commit()
