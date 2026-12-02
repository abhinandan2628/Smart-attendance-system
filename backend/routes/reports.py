"""
routes/reports.py - Real database attendance summaries and CSV/PDF download endpoints.
"""

from typing import Optional
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from database import get_db
from models import User
from report_service import (
    compute_reports_summary,
    generate_csv_bytes,
    generate_pdf_bytes,
    query_filtered_records,
    sanitize_export_filename,
)
from routes.auth import get_current_teacher
from schemas import ReportsSummaryResponse

router = APIRouter(prefix="/api/reports", tags=["Reports & Exports"])


@router.get("/summary", response_model=ReportsSummaryResponse)
def get_reports_summary(
    class_name: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """Return live database analytics for the Dashboard and Reports pages."""
    return compute_reports_summary(
        db=db,
        class_name=class_name.strip() if class_name else None,
        section=section.strip() if section else None,
        start_date=start_date.strip() if start_date else None,
        end_date=end_date.strip() if end_date else None,
    )


@router.get("/export/csv")
def export_csv(
    date: Optional[str] = Query(default=None),
    class_name: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    session_id: Optional[int] = Query(default=None),
    status: Optional[str] = Query(default=None),
    filename: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """Download filtered attendance records as a CSV file with safe filename headers."""
    rows = query_filtered_records(
        db=db,
        session_date=date.strip() if date else None,
        class_name=class_name.strip() if class_name else None,
        section=section.strip() if section else None,
        session_id=session_id,
        status=status.strip().lower() if status else None,
    )
    csv_bytes = generate_csv_bytes(rows)
    safe_filename = sanitize_export_filename(filename, "csv")

    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
    )


@router.get("/export/pdf")
def export_pdf(
    date: Optional[str] = Query(default=None),
    class_name: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    session_id: Optional[int] = Query(default=None),
    status: Optional[str] = Query(default=None),
    filename: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _current_teacher: User = Depends(get_current_teacher),
):
    """Download filtered attendance records and summary stats as a formatted PDF file."""
    rows = query_filtered_records(
        db=db,
        session_date=date.strip() if date else None,
        class_name=class_name.strip() if class_name else None,
        section=section.strip() if section else None,
        session_id=session_id,
        status=status.strip().lower() if status else None,
    )
    summary = compute_reports_summary(
        db=db,
        class_name=class_name.strip() if class_name else None,
        section=section.strip() if section else None,
    )
    pdf_bytes = generate_pdf_bytes(rows, summary)
    safe_filename = sanitize_export_filename(filename, "pdf")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
    )
