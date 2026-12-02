"""
report_service.py - Database report aggregation and CSV / PDF export helpers.

All dashboard numbers and report summaries are computed directly from SQLite
records (no hardcoded statistics). Export filenames are sanitized to block
path traversal attempts.
"""

import csv
import io
import os
import re
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Dict, List, Optional, Tuple

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from sqlalchemy import func
from sqlalchemy.orm import Session

from models import AttendanceRecord, AttendanceSession, Student
from schemas import (
    ClassSummaryItem,
    DailySummaryItem,
    DashboardOverview,
    ReportsSummaryResponse,
    SessionOut,
    SessionSummaryItem,
    StudentSummaryItem,
)


def sanitize_export_filename(requested_name: Optional[str], extension: str) -> str:
    """
    Sanitize an optional client-provided filename to prevent path traversal
    (e.g., '../../etc/passwd') and header injection.
    """
    ext = extension.lstrip(".").lower()
    if not requested_name:
        return f"attendance_report.{ext}"

    # Strip directory separators and path prefixes
    base = os.path.basename(requested_name.strip().replace("\\", "/"))
    if "." in base:
        base = base.rsplit(".", 1)[0]

    # Allow only safe ASCII filename characters
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", base).strip("_")
    if not safe_stem or safe_stem in {".", ".."}:
        safe_stem = "attendance_report"

    return f"{safe_stem[:64]}.{ext}"


def _calc_percentage(present: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((present / total) * 100.0, 1)


def _safe_csv_cell(value: object) -> str:
    """Escape leading spreadsheet formula characters (=, +, -, @) in CSV cells."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def _latin1_safe(text: object) -> str:
    """Ensure strings render cleanly with FPDF core Latin-1 fonts."""
    if text is None:
        return "-"
    return str(text).encode("latin-1", "replace").decode("latin-1")


def build_session_out(db: Session, session_obj: AttendanceSession) -> SessionOut:
    """Build a SessionOut schema enriched with live roster and attendance counts."""
    class_students = (
        db.query(Student)
        .filter(
            func.lower(Student.class_name) == session_obj.class_name.strip().lower(),
            func.lower(Student.section) == session_obj.section.strip().lower(),
        )
        .all()
    )
    records = (
        db.query(AttendanceRecord)
        .filter(AttendanceRecord.session_id == session_obj.id)
        .all()
    )
    present_count = sum(1 for r in records if r.status == "present")
    absent_count = sum(1 for r in records if r.status == "absent")

    return SessionOut(
        id=session_obj.id,
        session_code=session_obj.session_code,
        class_name=session_obj.class_name,
        section=session_obj.section,
        subject=session_obj.subject,
        session_date=session_obj.session_date,
        status=session_obj.status,
        started_at=session_obj.started_at,
        closed_at=session_obj.closed_at,
        created_by=session_obj.created_by,
        created_at=session_obj.created_at,
        total_students=len(class_students),
        enrolled_students=sum(1 for s in class_students if s.is_enrolled),
        present_count=present_count,
        absent_count=absent_count,
    )


def compute_reports_summary(
    db: Session,
    class_name: Optional[str] = None,
    section: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> ReportsSummaryResponse:
    """
    Calculate dashboard overview and daily, session-wise, class-wise,
    and student-wise attendance summaries from SQLite data.
    """
    students_query = db.query(Student)
    if class_name:
        students_query = students_query.filter(
            func.lower(Student.class_name) == class_name.strip().lower()
        )
    if section:
        students_query = students_query.filter(
            func.lower(Student.section) == section.strip().lower()
        )
    students = students_query.order_by(
        Student.class_name.asc(), Student.section.asc(), Student.roll_number.asc()
    ).all()

    sessions_query = db.query(AttendanceSession)
    if class_name:
        sessions_query = sessions_query.filter(
            func.lower(AttendanceSession.class_name) == class_name.strip().lower()
        )
    if section:
        sessions_query = sessions_query.filter(
            func.lower(AttendanceSession.section) == section.strip().lower()
        )
    if start_date:
        sessions_query = sessions_query.filter(AttendanceSession.session_date >= start_date)
    if end_date:
        sessions_query = sessions_query.filter(AttendanceSession.session_date <= end_date)
    sessions = sessions_query.order_by(
        AttendanceSession.session_date.desc(), AttendanceSession.id.desc()
    ).all()

    session_ids = [s.id for s in sessions]
    records: List[AttendanceRecord] = []
    if session_ids:
        records = (
            db.query(AttendanceRecord)
            .filter(AttendanceRecord.session_id.in_(session_ids))
            .all()
        )

    # Group records by session_id and student_id for fast in-memory aggregation
    records_by_session: Dict[int, List[AttendanceRecord]] = defaultdict(list)
    records_by_student: Dict[int, List[AttendanceRecord]] = defaultdict(list)
    for rec in records:
        records_by_session[rec.session_id].append(rec)
        records_by_student[rec.student_id].append(rec)

    # Dashboard overview (uses unfiltered totals when no filters passed, or filtered slice)
    all_students = db.query(Student).all()
    all_sessions = (
        db.query(AttendanceSession)
        .order_by(AttendanceSession.session_date.desc(), AttendanceSession.id.desc())
        .all()
    )
    conducted_sessions = [s for s in all_sessions if s.status in ("active", "completed")]
    today_str = date.today().isoformat()
    today_session_ids = [s.id for s in all_sessions if s.session_date == today_str]
    today_records = (
        db.query(AttendanceRecord)
        .filter(AttendanceRecord.session_id.in_(today_session_ids))
        .all()
        if today_session_ids
        else []
    )
    today_present = sum(1 for r in today_records if r.status == "present")
    today_pct = _calc_percentage(today_present, len(today_records))

    latest_session = conducted_sessions[0] if conducted_sessions else (all_sessions[0] if all_sessions else None)
    latest_present = 0
    latest_total = 0
    latest_label = None
    if latest_session:
        latest_recs = (
            db.query(AttendanceRecord)
            .filter(AttendanceRecord.session_id == latest_session.id)
            .all()
        )
        latest_present = sum(1 for r in latest_recs if r.status == "present")
        latest_total = len(latest_recs)
        latest_label = f"{latest_session.subject} ({latest_session.class_name}-{latest_session.section})"

    overview = DashboardOverview(
        total_students=len(all_students),
        total_enrolled_students=sum(1 for s in all_students if s.is_enrolled),
        total_sessions_conducted=len(conducted_sessions),
        active_sessions_count=sum(1 for s in all_sessions if s.status == "active"),
        today_attendance_percentage=today_pct,
        latest_session_present_count=latest_present,
        latest_session_total_count=latest_total,
        latest_session_label=latest_label,
    )

    recent_sessions = [build_session_out(db, s) for s in all_sessions[:5]]

    # 1. Daily summary
    daily_buckets: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"sessions": 0, "present": 0, "absent": 0}
    )
    for sess in sessions:
        daily_buckets[sess.session_date]["sessions"] += 1
        for rec in records_by_session.get(sess.id, []):
            if rec.status == "present":
                daily_buckets[sess.session_date]["present"] += 1
            else:
                daily_buckets[sess.session_date]["absent"] += 1

    daily_summary = [
        DailySummaryItem(
            date=day,
            sessions_count=vals["sessions"],
            present_count=vals["present"],
            absent_count=vals["absent"],
            total_marked=vals["present"] + vals["absent"],
            attendance_percentage=_calc_percentage(
                vals["present"], vals["present"] + vals["absent"]
            ),
        )
        for day, vals in sorted(daily_buckets.items(), key=lambda item: item[0], reverse=True)
    ]

    # 2. Session-wise summary
    session_summary: List[SessionSummaryItem] = []
    for sess in sessions:
        sess_recs = records_by_session.get(sess.id, [])
        p_cnt = sum(1 for r in sess_recs if r.status == "present")
        a_cnt = sum(1 for r in sess_recs if r.status == "absent")
        total_m = len(sess_recs)
        session_summary.append(
            SessionSummaryItem(
                session_id=sess.id,
                session_code=sess.session_code,
                session_date=sess.session_date,
                class_name=sess.class_name,
                section=sess.section,
                subject=sess.subject,
                status=sess.status,
                present_count=p_cnt,
                absent_count=a_cnt,
                total_marked=total_m,
                attendance_percentage=_calc_percentage(p_cnt, total_m),
            )
        )

    # 3. Class-wise summary (grouped case-insensitively by class & section)
    class_groups: Dict[Tuple[str, str], Dict[str, object]] = {}
    for st in students:
        key = (st.class_name.strip().lower(), st.section.strip().lower())
        if key not in class_groups:
            class_groups[key] = {
                "display_class": st.class_name.strip(),
                "display_section": st.section.strip(),
                "total_students": 0,
                "enrolled_students": 0,
                "sessions_count": 0,
                "present": 0,
                "absent": 0,
            }
        class_groups[key]["total_students"] += 1
        if st.is_enrolled:
            class_groups[key]["enrolled_students"] += 1

    for sess in sessions:
        key = (sess.class_name.strip().lower(), sess.section.strip().lower())
        if key not in class_groups:
            class_groups[key] = {
                "display_class": sess.class_name.strip(),
                "display_section": sess.section.strip(),
                "total_students": 0,
                "enrolled_students": 0,
                "sessions_count": 0,
                "present": 0,
                "absent": 0,
            }
        class_groups[key]["sessions_count"] += 1
        for rec in records_by_session.get(sess.id, []):
            if rec.status == "present":
                class_groups[key]["present"] += 1
            else:
                class_groups[key]["absent"] += 1

    class_summary = [
        ClassSummaryItem(
            class_name=str(vals["display_class"]),
            section=str(vals["display_section"]),
            total_students=int(vals["total_students"]),
            enrolled_students=int(vals["enrolled_students"]),
            sessions_count=int(vals["sessions_count"]),
            present_count=int(vals["present"]),
            absent_count=int(vals["absent"]),
            attendance_percentage=_calc_percentage(
                int(vals["present"]), int(vals["present"]) + int(vals["absent"])
            ),
        )
        for _key, vals in sorted(class_groups.items())
    ]

    # 4. Student-wise summary (with <75% low-attendance warning flag)
    student_summary: List[StudentSummaryItem] = []
    for st in students:
        st_recs = records_by_student.get(st.id, [])
        p_cnt = sum(1 for r in st_recs if r.status == "present")
        a_cnt = sum(1 for r in st_recs if r.status == "absent")
        total_m = len(st_recs)
        pct = _calc_percentage(p_cnt, total_m)
        student_summary.append(
            StudentSummaryItem(
                student_db_id=st.id,
                student_id=st.student_id,
                roll_number=st.roll_number,
                full_name=st.full_name,
                class_name=st.class_name,
                section=st.section,
                is_enrolled=st.is_enrolled,
                total_marked=total_m,
                present_count=p_cnt,
                absent_count=a_cnt,
                attendance_percentage=pct,
                low_attendance=(total_m > 0 and pct < 75.0),
            )
        )

    return ReportsSummaryResponse(
        overview=overview,
        recent_sessions=recent_sessions,
        daily_summary=daily_summary,
        session_summary=session_summary,
        class_summary=class_summary,
        student_summary=student_summary,
    )


def query_filtered_records(
    db: Session,
    session_date: Optional[str] = None,
    class_name: Optional[str] = None,
    section: Optional[str] = None,
    session_id: Optional[int] = None,
    status: Optional[str] = None,
) -> List[Tuple[AttendanceRecord, AttendanceSession, Student]]:
    """Fetch joined attendance records matching optional report/export filters."""
    query = (
        db.query(AttendanceRecord, AttendanceSession, Student)
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)
        .join(Student, AttendanceRecord.student_id == Student.id)
    )
    if session_date:
        query = query.filter(AttendanceSession.session_date == session_date)
    if class_name:
        query = query.filter(
            func.lower(AttendanceSession.class_name) == class_name.strip().lower()
        )
    if section:
        query = query.filter(
            func.lower(AttendanceSession.section) == section.strip().lower()
        )
    if session_id is not None:
        query = query.filter(AttendanceRecord.session_id == session_id)
    if status:
        query = query.filter(AttendanceRecord.status == status)

    return query.order_by(
        AttendanceSession.session_date.desc(),
        AttendanceRecord.marked_at.desc(),
    ).all()


def generate_csv_bytes(
    rows: List[Tuple[AttendanceRecord, AttendanceSession, Student]]
) -> bytes:
    """Render filtered attendance records into a clean UTF-8 CSV byte payload."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "Session Code",
        "Date",
        "Class",
        "Section",
        "Subject",
        "Student ID",
        "Roll Number",
        "Student Name",
        "Status",
        "Verification Method",
        "Confidence Score",
        "Marked At",
        "Notes",
    ])

    for rec, sess, student in rows:
        conf_str = (
            f"{rec.confidence_score * 100:.1f}%"
            if rec.confidence_score is not None
            else "-"
        )
        writer.writerow([
            _safe_csv_cell(sess.session_code),
            _safe_csv_cell(sess.session_date),
            _safe_csv_cell(sess.class_name),
            _safe_csv_cell(sess.section),
            _safe_csv_cell(sess.subject),
            _safe_csv_cell(student.student_id),
            _safe_csv_cell(student.roll_number),
            _safe_csv_cell(student.full_name),
            _safe_csv_cell(rec.status.upper()),
            _safe_csv_cell(rec.verification_method),
            _safe_csv_cell(conf_str),
            _safe_csv_cell(
                rec.marked_at.replace(tzinfo=timezone.utc)
                .astimezone()
                .strftime("%Y-%m-%d %H:%M:%S %Z")
            ),
            _safe_csv_cell(rec.notes or ""),
        ])

    return buffer.getvalue().encode("utf-8")


def generate_pdf_bytes(
    rows: List[Tuple[AttendanceRecord, AttendanceSession, Student]],
    summary: ReportsSummaryResponse,
) -> bytes:
    """Render attendance summaries and detailed records into an academic PDF report."""
    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    # Title banner
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(
        0,
        9,
        "Smart Attendance System - Attendance Report",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )

    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(71, 85, 105)
    generated_local = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    pdf.cell(
        0,
        6,
        _latin1_safe(
            f"Generated on {generated_local} | "
            f"Enrolled Students: {summary.overview.total_enrolled_students}/{summary.overview.total_students} | "
            f"Sessions Conducted: {summary.overview.total_sessions_conducted} | "
            f"Records Included: {len(rows)}"
        ),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.ln(4)

    # Student-wise low attendance alert section (if any)
    low_students = [s for s in summary.student_summary if s.low_attendance]
    if low_students:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(180, 83, 9)
        pdf.cell(
            0,
            7,
            f"Low Attendance Alerts (< 75%): {len(low_students)} student(s)",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(15, 23, 42)
        alert_names = ", ".join(
            f"{s.full_name} ({s.student_id}: {s.attendance_percentage}%)"
            for s in low_students[:8]
        )
        if len(low_students) > 8:
            alert_names += f" (+{len(low_students) - 8} more)"
        pdf.multi_cell(0, 5, _latin1_safe(alert_names))
        pdf.ln(3)

    # Detailed Attendance Table
    headers = [
        ("Date", 24),
        ("Session", 34),
        ("Class-Sec", 28),
        ("Subject", 44),
        ("Student ID", 26),
        ("Student Name", 48),
        ("Status", 22),
        ("Method", 32),
        ("Conf.", 19),
    ]

    def draw_table_header() -> None:
        pdf.set_fill_color(15, 118, 110)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 9)
        for title, width in headers:
            pdf.cell(width, 8, title, border=1, fill=True, align="L")
        pdf.ln()

    draw_table_header()

    if not rows:
        pdf.set_text_color(71, 85, 105)
        pdf.set_font("Helvetica", "I", 10)
        pdf.cell(
            sum(w for _, w in headers),
            10,
            "No attendance records matched the selected filters.",
            border=1,
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            align="C",
        )
    else:
        pdf.set_font("Helvetica", "", 8.5)
        for idx, (rec, sess, student) in enumerate(rows):
            if pdf.get_y() > 185:
                pdf.add_page()
                draw_table_header()
                pdf.set_font("Helvetica", "", 8.5)

            fill = idx % 2 == 1
            pdf.set_fill_color(248, 250, 252)
            pdf.set_text_color(15, 23, 42)

            conf_str = (
                f"{rec.confidence_score * 100:.0f}%"
                if rec.confidence_score is not None
                else "-"
            )
            values = [
                sess.session_date,
                sess.session_code[:16],
                f"{sess.class_name}-{sess.section}"[:14],
                sess.subject[:24],
                student.student_id[:13],
                student.full_name[:26],
                rec.status.upper(),
                rec.verification_method[:17],
                conf_str,
            ]
            for (_, width), val in zip(headers, values):
                pdf.cell(width, 7, _latin1_safe(val), border=1, fill=fill, align="L")
            pdf.ln()

    return bytes(pdf.output())
