"""
AuditReportService — Persists and retrieves Resume Audit reports in SQLite.
"""

import json
from datetime import datetime, timezone
from db import get_connection, init_db


def _row_to_dict(row, include_full=True):
    item = {
        "id": row["id"],
        "resume_label": row["resume_label"],
        "resume_source": row["resume_source"],
        "resume_version_id": row["resume_version_id"],
        "jd_id": row["jd_id"],
        "jd_match_score": row["jd_match_score"],
        "ats_score": row["ats_score"],
        "optimized_version_id": row["optimized_version_id"],
        "storage_object_key": row["storage_object_key"] if "storage_object_key" in row.keys() else "",
        "created_at": row["created_at"],
    }
    if include_full:
        item["resume_text"] = row["resume_text"] or ""
        item["jd_text"] = row["jd_text"] or ""
        for col, key, default in (
            ("parsed_resume_json", "parsed_resume", {}),
            ("jd_compatibility_json", "jd_compatibility", {}),
            ("ats_validation_json", "ats_validation", {}),
            ("keyword_analysis_json", "keyword_analysis", {}),
            ("issues_json", "issues", []),
            ("matched_skills_json", "matched_skills", []),
            ("missing_skills_json", "missing_skills", []),
            ("recommendations_json", "recommendations", []),
        ):
            try:
                item[key] = json.loads(row[col] or json.dumps(default))
            except (TypeError, ValueError):
                item[key] = default
    return item


class AuditReportService:
    """SQLite CRUD service for saved Resume Audit reports, strictly scoped per account."""

    @staticmethod
    def save_report(
        resume_label,
        resume_source,
        resume_text,
        parsed_resume,
        jd_text,
        jd_compat,
        ats_val,
        keyword_report,
        recommendations,
        jd_id=None,
        resume_version_id=None,
        optimized_version_id=None,
        storage_object_key="",
        user_id=None,
    ):
        init_db()
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO audit_reports (
                    user_id, resume_label, resume_source, resume_version_id, resume_text,
                    parsed_resume_json, jd_id, jd_text, jd_match_score, ats_score,
                    jd_compatibility_json, ats_validation_json, keyword_analysis_json,
                    issues_json, matched_skills_json, missing_skills_json,
                    recommendations_json, optimized_version_id, storage_object_key, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(user_id) if user_id else None,
                    (resume_label or "Resume")[:140],
                    resume_source or "upload",
                    resume_version_id,
                    (resume_text or "")[:35000],
                    json.dumps(parsed_resume or {}),
                    jd_id,
                    (jd_text or "")[:25000],
                    float((jd_compat or {}).get("score", 0)),
                    float((ats_val or {}).get("score", 0)),
                    json.dumps(jd_compat or {}),
                    json.dumps(ats_val or {}),
                    json.dumps(keyword_report or {}),
                    json.dumps((ats_val or {}).get("issues", [])),
                    json.dumps((jd_compat or {}).get("matched_skills", [])),
                    json.dumps((jd_compat or {}).get("missing_skills", [])),
                    json.dumps(recommendations or []),
                    optimized_version_id,
                    (storage_object_key or "")[:500],
                    now,
                ),
            )
            conn.commit()
            new_id = cur.lastrowid
        return AuditReportService.get_report(new_id, user_id=user_id)

    @staticmethod
    def list_reports(limit=30, user_id=None):
        init_db()
        cols = (
            "id, resume_label, resume_source, resume_version_id, jd_id, "
            "jd_match_score, ats_score, optimized_version_id, storage_object_key, created_at"
        )
        with get_connection(readonly=True) as conn:
            if user_id:
                rows = conn.execute(
                    f"SELECT {cols} FROM audit_reports WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                    (int(user_id), int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT {cols} FROM audit_reports WHERE user_id IS NULL ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [_row_to_dict(r, include_full=False) for r in rows]

    @staticmethod
    def get_report(report_id, user_id=None):
        init_db()
        with get_connection(readonly=True) as conn:
            if user_id:
                row = conn.execute(
                    "SELECT * FROM audit_reports WHERE id = ? AND user_id = ?",
                    (int(report_id), int(user_id)),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM audit_reports WHERE id = ? AND user_id IS NULL",
                    (int(report_id),),
                ).fetchone()
        return _row_to_dict(row, include_full=True) if row else None

    @staticmethod
    def get_storage_key(report_id, user_id=None):
        """Lightweight single-column lookup for fast delete cleanup."""
        init_db()
        with get_connection(readonly=True) as conn:
            if user_id:
                row = conn.execute(
                    "SELECT storage_object_key FROM audit_reports WHERE id = ? AND user_id = ?",
                    (int(report_id), int(user_id)),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT storage_object_key FROM audit_reports WHERE id = ? AND user_id IS NULL",
                    (int(report_id),),
                ).fetchone()
        return (row["storage_object_key"] or "") if row else ""

    @staticmethod
    def link_optimized_version(report_id, version_id, user_id=None):
        init_db()
        with get_connection() as conn:
            if user_id:
                conn.execute(
                    "UPDATE audit_reports SET optimized_version_id = ? WHERE id = ? AND user_id = ?",
                    (int(version_id), int(report_id), int(user_id)),
                )
            else:
                conn.execute(
                    "UPDATE audit_reports SET optimized_version_id = ? WHERE id = ? AND user_id IS NULL",
                    (int(version_id), int(report_id)),
                )
            conn.commit()
        return AuditReportService.get_report(report_id, user_id=user_id)

    @staticmethod
    def delete_report(report_id, user_id=None):
        init_db()
        with get_connection() as conn:
            if user_id:
                cur = conn.execute("DELETE FROM audit_reports WHERE id = ? AND user_id = ?", (int(report_id), int(user_id)))
            else:
                cur = conn.execute("DELETE FROM audit_reports WHERE id = ? AND user_id IS NULL", (int(report_id),))
            conn.commit()
            return cur.rowcount > 0
