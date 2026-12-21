"""
ApplicationTrackerService — Module 10: Full job application CRUD across 8 stages
with status statistics and progress metrics.
"""

from datetime import datetime, timezone
from db import get_connection, init_db

VALID_STATUSES = [
    "Interested",
    "Applied",
    "Assessment",
    "Interview Scheduled",
    "Interview Completed",
    "Offer Received",
    "Rejected",
    "Withdrawn",
]


class ApplicationTrackerService:
    """Tracks job applications and produces summary statistics."""

    @staticmethod
    def list_applications(user_id=None):
        init_db()
        with get_connection(readonly=True) as conn:
            if user_id:
                rows = conn.execute("SELECT * FROM applications WHERE user_id = ? ORDER BY id DESC", (int(user_id),)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM applications WHERE user_id IS NULL ORDER BY id DESC").fetchall()
        items = [dict(r) for r in rows]
        counts = {s: 0 for s in VALID_STATUSES}
        for it in items:
            st = it.get("status", "Interested")
            counts[st] = counts.get(st, 0) + 1
        return {"applications": items, "stats": {"total": len(items), "by_status": counts}}

    @staticmethod
    def create(payload, user_id=None):
        init_db()
        company = str(payload.get("company") or "").strip()[:120]
        job_title = str(payload.get("job_title") or "").strip()[:120]
        if not company or not job_title:
            raise ValueError("Company name and job title are required.")
        status = str(payload.get("status") or "Interested").strip()
        if status not in VALID_STATUSES:
            status = "Interested"
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO applications (
                    user_id, company, job_title, job_description, resume_version_id,
                    application_date, application_url, interview_date, notes, status,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(user_id) if user_id else None,
                    company,
                    job_title,
                    str(payload.get("job_description") or "")[:10000],
                    payload.get("resume_version_id") or None,
                    str(payload.get("application_date") or "")[:30],
                    str(payload.get("application_url") or "")[:500],
                    str(payload.get("interview_date") or "")[:30],
                    str(payload.get("notes") or "")[:2000],
                    status,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM applications WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    @staticmethod
    def update_status(app_id, status, notes=None, interview_date=None, user_id=None):
        init_db()
        if status not in VALID_STATUSES:
            raise ValueError("Invalid application status.")
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            if user_id:
                existing = conn.execute("SELECT * FROM applications WHERE id = ? AND user_id = ?", (int(app_id), int(user_id))).fetchone()
            else:
                existing = conn.execute("SELECT * FROM applications WHERE id = ? AND user_id IS NULL", (int(app_id),)).fetchone()
            if not existing:
                return None
            conn.execute(
                "UPDATE applications SET status = ?, notes = ?, interview_date = ?, updated_at = ? WHERE id = ?",
                (
                    status,
                    existing["notes"] if notes is None else str(notes)[:2000],
                    existing["interview_date"] if interview_date is None else str(interview_date)[:30],
                    now,
                    int(app_id),
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM applications WHERE id = ?", (int(app_id),)).fetchone()
        return dict(row)

    @staticmethod
    def delete(app_id, user_id=None):
        init_db()
        with get_connection() as conn:
            if user_id:
                cur = conn.execute("DELETE FROM applications WHERE id = ? AND user_id = ?", (int(app_id), int(user_id)))
            else:
                cur = conn.execute("DELETE FROM applications WHERE id = ? AND user_id IS NULL", (int(app_id),))
            conn.commit()
            return cur.rowcount > 0
