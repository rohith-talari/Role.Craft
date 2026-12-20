import os
import sqlite3
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent / "data"
if os.environ.get("RESUMEBRUT_DB_PATH"):
    DB_PATH = Path(os.environ["RESUMEBRUT_DB_PATH"])
elif os.environ.get("VERCEL"):
    # Vercel serverless filesystem is read-only outside /tmp
    DB_PATH = Path("/tmp/resumebrut.db")
else:
    DB_PATH = DB_DIR / "resumebrut.db"


def get_connection():
    """Return a SQLite connection with row access by column name."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    """Create tables if they do not exist (idempotent, non-destructive)."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS master_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                profile_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS job_descriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT DEFAULT '',
                company TEXT DEFAULT '',
                raw_text TEXT NOT NULL,
                parsed_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS resume_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version_name TEXT NOT NULL,
                target_job_title TEXT DEFAULT '',
                company TEXT DEFAULT '',
                jd_id INTEGER,
                jd_text TEXT DEFAULT '',
                template_key TEXT DEFAULT 'executive',
                accent_key TEXT DEFAULT 'yellow',
                content_json TEXT NOT NULL,
                skill_match_json TEXT DEFAULT '{}',
                ats_report_json TEXT DEFAULT '{}',
                optimization_mode TEXT DEFAULT 'deterministic',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (jd_id) REFERENCES job_descriptions(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS audit_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                resume_label TEXT NOT NULL,
                resume_source TEXT DEFAULT 'upload',
                resume_version_id INTEGER,
                resume_text TEXT DEFAULT '',
                parsed_resume_json TEXT DEFAULT '{}',
                jd_id INTEGER,
                jd_text TEXT DEFAULT '',
                jd_match_score REAL DEFAULT 0,
                ats_score REAL DEFAULT 0,
                jd_compatibility_json TEXT DEFAULT '{}',
                ats_validation_json TEXT DEFAULT '{}',
                keyword_analysis_json TEXT DEFAULT '{}',
                issues_json TEXT DEFAULT '[]',
                matched_skills_json TEXT DEFAULT '[]',
                missing_skills_json TEXT DEFAULT '[]',
                recommendations_json TEXT DEFAULT '[]',
                optimized_version_id INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY (jd_id) REFERENCES job_descriptions(id) ON DELETE SET NULL,
                FOREIGN KEY (resume_version_id) REFERENCES resume_versions(id) ON DELETE SET NULL,
                FOREIGN KEY (optimized_version_id) REFERENCES resume_versions(id) ON DELETE SET NULL
            );
            """
        )
        conn.commit()
