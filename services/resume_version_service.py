"""
ResumeVersionService — Manages multiple independent JD-specific resume versions
in SQLite. Never overwrites the master candidate profile.
"""

import json
from datetime import datetime, timezone
from db import get_connection, init_db


def _row_to_dict(row, include_body=True):
    item = {
        "id": row["id"],
        "version_name": row["version_name"],
        "target_job_title": row["target_job_title"],
        "company": row["company"],
        "jd_id": row["jd_id"],
        "template_key": row["template_key"],
        "accent_key": row["accent_key"],
        "optimization_mode": row["optimization_mode"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    try:
        ats = json.loads(row["ats_report_json"] or "{}")
    except ValueError:
        ats = {}
    item["ats_score"] = ats.get("total_score", 0)
    item["ats_label"] = ats.get("label", "")

    if include_body:
        item["jd_text"] = row["jd_text"] or ""
        try:
            item["content"] = json.loads(row["content_json"] or "{}")
        except ValueError:
            item["content"] = {}
        try:
            item["skill_match"] = json.loads(row["skill_match_json"] or "{}")
        except ValueError:
            item["skill_match"] = {}
        item["ats_report"] = ats
    return item


class ResumeVersionService:
    """CRUD service for job-specific optimized resume versions, strictly scoped per account."""

    @staticmethod
    def create_version(
        version_name,
        content,
        target_job_title="",
        company="",
        jd_id=None,
        jd_text="",
        template_key="executive",
        accent_key="yellow",
        skill_match=None,
        ats_report=None,
        optimization_mode="deterministic",
        user_id=None,
    ):
        init_db()
        now = datetime.now(timezone.utc).isoformat()
        clean_name = (version_name or target_job_title or "Tailored Resume").strip()[:120]

        with get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO resume_versions (
                    user_id, version_name, target_job_title, company, jd_id, jd_text,
                    template_key, accent_key, content_json, skill_match_json,
                    ats_report_json, optimization_mode, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(user_id) if user_id else None,
                    clean_name,
                    (target_job_title or "").strip()[:120],
                    (company or "").strip()[:100],
                    jd_id,
                    (jd_text or "")[:25000],
                    template_key or "executive",
                    accent_key or "yellow",
                    json.dumps(content or {}),
                    json.dumps(skill_match or {}),
                    json.dumps(ats_report or {}),
                    optimization_mode or "deterministic",
                    now,
                    now,
                ),
            )
            conn.commit()
            new_id = cur.lastrowid
        return ResumeVersionService.get_version(new_id, user_id=user_id)

    @staticmethod
    def list_versions(limit=50, user_id=None):
        init_db()
        cols = (
            "id, version_name, target_job_title, company, jd_id, template_key, "
            "accent_key, optimization_mode, ats_report_json, created_at, updated_at"
        )
        with get_connection(readonly=True) as conn:
            if user_id:
                rows = conn.execute(
                    f"SELECT {cols} FROM resume_versions WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                    (int(user_id), int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT {cols} FROM resume_versions WHERE user_id IS NULL ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [_row_to_dict(r, include_body=False) for r in rows]

    @staticmethod
    def get_version(version_id, user_id=None):
        init_db()
        with get_connection(readonly=True) as conn:
            if user_id:
                row = conn.execute(
                    "SELECT * FROM resume_versions WHERE id = ? AND user_id = ?",
                    (int(version_id), int(user_id)),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM resume_versions WHERE id = ? AND user_id IS NULL",
                    (int(version_id),),
                ).fetchone()
        return _row_to_dict(row, include_body=True) if row else None

    @staticmethod
    def update_version(version_id, content=None, version_name=None, ats_report=None, user_id=None):
        init_db()
        existing = ResumeVersionService.get_version(version_id, user_id=user_id)
        if not existing:
            return None
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            if user_id:
                conn.execute(
                    """
                    UPDATE resume_versions
                    SET version_name = ?,
                        content_json = ?,
                        ats_report_json = ?,
                        updated_at = ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (
                        (version_name or existing["version_name"]).strip()[:120],
                        json.dumps(content if content is not None else existing["content"]),
                        json.dumps(ats_report if ats_report is not None else existing["ats_report"]),
                        now,
                        int(version_id),
                        int(user_id),
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE resume_versions
                    SET version_name = ?,
                        content_json = ?,
                        ats_report_json = ?,
                        updated_at = ?
                    WHERE id = ? AND user_id IS NULL
                    """,
                    (
                        (version_name or existing["version_name"]).strip()[:120],
                        json.dumps(content if content is not None else existing["content"]),
                        json.dumps(ats_report if ats_report is not None else existing["ats_report"]),
                        now,
                        int(version_id),
                    ),
                )
            conn.commit()
        return ResumeVersionService.get_version(version_id, user_id=user_id)

    @staticmethod
    def delete_version(version_id, user_id=None):
        init_db()
        with get_connection() as conn:
            if user_id:
                cur = conn.execute("DELETE FROM resume_versions WHERE id = ? AND user_id = ?", (int(version_id), int(user_id)))
            else:
                cur = conn.execute("DELETE FROM resume_versions WHERE id = ? AND user_id IS NULL", (int(version_id),))
            conn.commit()
            return cur.rowcount > 0
