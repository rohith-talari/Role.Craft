"""
JobDescriptionService — Validates, sanitizes, analyzes, and persists Job Descriptions.
"""

import json
import re
from datetime import datetime, timezone
from db import get_connection, init_db
from services.jd_parsing_service import JDParsingService, MAX_JD_LENGTH


class JDValidationError(ValueError):
    """Raised when a pasted job description fails input validation."""


def sanitize_text(text):
    """Strip null bytes and normalize excessive control chars."""
    if text is None:
        return ""
    cleaned = str(text).replace("\x00", "")
    cleaned = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", cleaned)
    return cleaned.strip()


class JobDescriptionService:
    """High-level service managing JD validation, parsing, and SQLite storage."""

    @staticmethod
    def validate_jd(raw_text):
        text = sanitize_text(raw_text)
        if not text:
            raise JDValidationError("Please paste a job description to analyze.")
        if len(text) < 20:
            raise JDValidationError("Job description is too short. Paste at least a sentence or bullet list of requirements.")
        alnum_count = sum(1 for ch in text if ch.isalnum())
        if alnum_count < 15:
            raise JDValidationError("Job description does not contain enough readable text.")
        return text

    @staticmethod
    def analyze_and_save(raw_text, save=True, use_ai=True):
        clean = JobDescriptionService.validate_jd(raw_text)
        parsed = JDParsingService.parse(clean, use_ai=use_ai)
        jd_id = None
        now = datetime.now(timezone.utc).isoformat()

        if save:
            init_db()
            with get_connection() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO job_descriptions (title, company, raw_text, parsed_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        parsed.get("job_title", ""),
                        parsed.get("company", ""),
                        clean[:MAX_JD_LENGTH],
                        json.dumps(parsed),
                        now,
                    ),
                )
                conn.commit()
                jd_id = cur.lastrowid

        return {
            "id": jd_id,
            "parsed": parsed,
            "created_at": now,
            "raw_length": len(clean),
            "truncated": parsed.get("truncated", False),
        }

    @staticmethod
    def get_by_id(jd_id):
        init_db()
        with get_connection(readonly=True) as conn:
            row = conn.execute(
                "SELECT id, title, company, raw_text, parsed_json, created_at FROM job_descriptions WHERE id = ?",
                (jd_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "title": row["title"],
            "company": row["company"],
            "raw_text": row["raw_text"],
            "parsed": json.loads(row["parsed_json"]),
            "created_at": row["created_at"],
        }

    @staticmethod
    def list_recent(limit=15):
        init_db()
        with get_connection(readonly=True) as conn:
            rows = conn.execute(
                "SELECT id, title, company, created_at FROM job_descriptions ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]
