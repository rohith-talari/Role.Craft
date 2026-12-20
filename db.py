import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent / "data"
if os.environ.get("RESUMEBRUT_DB_PATH"):
    DB_PATH = Path(os.environ["RESUMEBRUT_DB_PATH"])
elif os.environ.get("VERCEL"):
    # Vercel serverless filesystem is read-only outside /tmp
    DB_PATH = Path("/tmp/resumebrut.db")
else:
    DB_PATH = DB_DIR / "resumebrut.db"

DEFAULT_PLANS = [
    {
        "code": "free",
        "name": "Free Plan",
        "monthly_price_inr": 0,
        "yearly_price_inr": 0,
        "limits": {
            "resume_generations": 3,
            "jd_analyses": 5,
            "ats_audits": 3,
            "project_enhancements": 3,
            "truth_checks": 2,
            "linkedin_analyses": 1,
            "github_analyses": 1,
            "interview_sessions": 0,
            "career_gap_analyses": 1,
            "saved_resumes": 1,
            "applications": 5,
        },
        "features": [
            "Basic resume builder & live A4 preview",
            "ATS-friendly templates",
            "1 saved resume version",
            "Basic JD matching & ATS audit",
            "PDF & DOCX exports",
        ],
    },
    {
        "code": "pro",
        "name": "Pro Plan",
        "monthly_price_inr": 199,
        "yearly_price_inr": 1990,
        "limits": {
            "resume_generations": 50,
            "jd_analyses": 100,
            "ats_audits": 50,
            "project_enhancements": 50,
            "truth_checks": 50,
            "linkedin_analyses": 25,
            "github_analyses": 10,
            "interview_sessions": 5,
            "career_gap_analyses": 20,
            "saved_resumes": 25,
            "applications": 50,
        },
        "features": [
            "Everything in Free",
            "Multiple resume versions & full history",
            "Resume Truth Engine & fact verification",
            "AI Project Description Enhancer",
            "LinkedIn Profile Optimizer",
            "Advanced ATS & JD optimization reports",
        ],
    },
    {
        "code": "career_elite",
        "name": "Career Elite Plan",
        "monthly_price_inr": 399,
        "yearly_price_inr": 3990,
        "limits": {
            "resume_generations": 500,
            "jd_analyses": 500,
            "ats_audits": 500,
            "project_enhancements": 500,
            "truth_checks": 500,
            "linkedin_analyses": 200,
            "github_analyses": 200,
            "interview_sessions": 100,
            "career_gap_analyses": 200,
            "saved_resumes": 200,
            "applications": 500,
        },
        "features": [
            "Everything in Pro",
            "AI Interview Simulator with evaluations",
            "Career Gap Analyzer & learning roadmaps",
            "Recruiter Perspective Simulator (3 lenses)",
            "GitHub Public Profile Analyzer",
            "Job Match Finder & Application Tracker",
        ],
    },
]


def get_storage_status():
    """Return honest status about current persistence backend."""
    if os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL"):
        return {"backend": "postgres", "is_ephemeral": False, "label": "PostgreSQL (Persistent)"}
    if os.environ.get("VERCEL"):
        return {
            "backend": "vercel_tmp_sqlite",
            "is_ephemeral": True,
            "label": "Vercel /tmp SQLite (Ephemeral — resets on cold starts)",
        }
    return {"backend": "local_sqlite", "is_ephemeral": False, "label": "Local SQLite (Persistent)"}


def _ensure_column(conn, table, column, col_def):
    """Idempotent SQLite migration helper to add columns without losing data."""
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def get_connection():
    """Return a SQLite connection with row access by column name."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    """Create all tables and seed configurable SaaS plans idempotently."""
    now = datetime.now(timezone.utc).isoformat()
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

            -- ---- ROLE.CRAFT 2.0 SAAS & CAREER INTELLIGENCE ----
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name TEXT DEFAULT '',
                role TEXT DEFAULT 'user',
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS subscription_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                monthly_price_inr INTEGER NOT NULL DEFAULT 0,
                yearly_price_inr INTEGER NOT NULL DEFAULT 0,
                limits_json TEXT NOT NULL DEFAULT '{}',
                features_json TEXT NOT NULL DEFAULT '[]',
                is_active INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                plan_code TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                billing_cycle TEXT NOT NULL DEFAULT 'monthly',
                razorpay_subscription_id TEXT DEFAULT '',
                current_period_end TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (plan_code) REFERENCES subscription_plans(code)
            );

            CREATE TABLE IF NOT EXISTS payment_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                plan_code TEXT NOT NULL,
                billing_cycle TEXT NOT NULL DEFAULT 'monthly',
                amount_inr INTEGER NOT NULL,
                currency TEXT NOT NULL DEFAULT 'INR',
                gateway TEXT NOT NULL DEFAULT 'razorpay',
                razorpay_order_id TEXT UNIQUE,
                razorpay_payment_id TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'created',
                meta_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS payment_webhook_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                event_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                processed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS usage_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                feature_key TEXT NOT NULL,
                period_ym TEXT NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, feature_key, period_ym),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                company TEXT NOT NULL,
                job_title TEXT NOT NULL,
                job_description TEXT DEFAULT '',
                resume_version_id INTEGER,
                application_date TEXT DEFAULT '',
                application_url TEXT DEFAULT '',
                interview_date TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Interested',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (resume_version_id) REFERENCES resume_versions(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS interview_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                role_title TEXT NOT NULL,
                company TEXT DEFAULT '',
                experience_level TEXT DEFAULT 'fresher',
                interview_type TEXT DEFAULT 'technical',
                questions_json TEXT DEFAULT '[]',
                evaluation_json TEXT DEFAULT '{}',
                overall_score REAL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS admin_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_user_id INTEGER,
                action TEXT NOT NULL,
                target TEXT DEFAULT '',
                details_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id INTEGER PRIMARY KEY,
                profile_json TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_user_subs_user ON user_subscriptions(user_id);
            CREATE INDEX IF NOT EXISTS idx_tx_user ON payment_transactions(user_id);
            CREATE INDEX IF NOT EXISTS idx_usage_lookup ON usage_records(user_id, feature_key, period_ym);
            CREATE INDEX IF NOT EXISTS idx_apps_status ON applications(status);
            """
        )

        # Safe non-destructive migrations for per-account ownership
        _ensure_column(conn, "resume_versions", "user_id", "INTEGER")
        _ensure_column(conn, "audit_reports", "user_id", "INTEGER")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_resume_versions_user ON resume_versions(user_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_reports_user ON audit_reports(user_id);")

        # Seed default configurable plans without overwriting admin edits
        for plan in DEFAULT_PLANS:
            conn.execute(
                """
                INSERT OR IGNORE INTO subscription_plans (
                    code, name, monthly_price_inr, yearly_price_inr,
                    limits_json, features_json, is_active, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    plan["code"],
                    plan["name"],
                    plan["monthly_price_inr"],
                    plan["yearly_price_inr"],
                    json.dumps(plan["limits"]),
                    json.dumps(plan["features"]),
                    now,
                ),
            )
        conn.commit()
