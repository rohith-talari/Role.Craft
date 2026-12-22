import json
import os
import re
import sqlite3
import ssl
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent


def _load_local_env_files():
    """Load .env and .env.local into os.environ without overriding existing env vars."""
    # Never load local files on Vercel serverless runtime
    if os.environ.get("VERCEL"):
        return
    for filename in (".env", ".env.local"):
        env_path = BASE_DIR / filename
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                key, value = line.split("=", 1)
                key = key.strip()
                if not key or key in os.environ:
                    continue
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                    value = value[1:-1]
                os.environ[key] = value
        except OSError:
            pass


_load_local_env_files()

DB_DIR = BASE_DIR / "data"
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
        "daily_price_inr": 0,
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
        "code": "daily_pass",
        "name": "Daily Pass",
        "daily_price_inr": 50,
        "monthly_price_inr": 0,
        "yearly_price_inr": 0,
        "limits": {
            "resume_generations": 10,
            "jd_analyses": 15,
            "ats_audits": 10,
            "project_enhancements": 8,
            "truth_checks": 8,
            "linkedin_analyses": 3,
            "github_analyses": 2,
            "interview_sessions": 3,
            "career_gap_analyses": 5,
            "saved_resumes": 5,
            "applications": 15,
        },
        "features": [
            "24-hour access to core resume essentials",
            "Up to 10 optimized resumes & 10 ATS audits",
            "15 JD analyses & keyword matching reports",
            "Up to 5 saved resume versions",
            "Truth Check, Project Enhancer & 3 interview rounds",
            "PDF & DOCX exports (valid 1 day)",
        ],
    },
    {
        "code": "pro",
        "name": "Pro Plan",
        "daily_price_inr": 0,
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
        "daily_price_inr": 0,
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

_TABLES_WITH_ID = {
    "job_descriptions",
    "resume_versions",
    "audit_reports",
    "users",
    "subscription_plans",
    "user_subscriptions",
    "payment_transactions",
    "payment_webhook_events",
    "usage_records",
    "applications",
    "interview_sessions",
    "admin_audit_logs",
    "job_analyses",
    "ats_analyses",
    "resume_optimizations",
    "ai_usage",
}

_INSERT_TABLE_RE = re.compile(r"^\s*INSERT\s+INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)\b", re.IGNORECASE)
_RETURNING_RE = re.compile(r"\bRETURNING\b", re.IGNORECASE)
_DO_NOTHING_RE = re.compile(r"\bDO\s+NOTHING\b", re.IGNORECASE)

_INIT_DONE_KEYS = set()
_PG_THREAD_LOCAL = threading.local()
_REQUIRED_TABLES = (
    "master_profile",
    "job_descriptions",
    "resume_versions",
    "audit_reports",
    "users",
    "subscription_plans",
    "user_subscriptions",
    "payment_transactions",
    "payment_webhook_events",
    "usage_records",
    "applications",
    "interview_sessions",
    "admin_audit_logs",
    "user_profiles",
    "job_analyses",
    "ats_analyses",
    "resume_optimizations",
    "ai_usage",
)


def _close_cached_pg_conn(slot=None):
    slots = (slot,) if slot else ("pg_rw_conn", "pg_ro_conn")
    for name in slots:
        cached = getattr(_PG_THREAD_LOCAL, name, None)
        if cached is not None:
            try:
                cached.close()
            except Exception:
                pass
        setattr(_PG_THREAD_LOCAL, name, None)
        setattr(_PG_THREAD_LOCAL, f"{name}_url", None)


def get_database_url():
    """Return configured PostgreSQL connection URL, or empty string if using SQLite."""
    raw = (os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or "").strip()
    if raw.startswith(("postgres://", "postgresql://")):
        return raw
    return ""


def is_postgres():
    """True when the active database backend is PostgreSQL (e.g., Neon)."""
    return bool(get_database_url())


def reset_db_init_cache():
    """Clear the schema initialization cache (useful for isolated test runs)."""
    _INIT_DONE_KEYS.clear()


def get_storage_status():
    """Return honest status about the active persistence backend."""
    if is_postgres():
        return {"backend": "postgres", "is_ephemeral": False, "label": "PostgreSQL (Persistent)"}
    if os.environ.get("VERCEL"):
        return {
            "backend": "vercel_tmp_sqlite",
            "is_ephemeral": True,
            "label": "Vercel /tmp SQLite (Ephemeral — resets on cold starts)",
        }
    return {"backend": "local_sqlite", "is_ephemeral": False, "label": "Local SQLite (Persistent)"}


def _translate_qmark_to_pyformat(sql):
    """
    Convert SQLite '?' placeholders to PostgreSQL '%s' outside single-quoted literals,
    and escape literal '%' so pg8000 does not treat them as format placeholders.
    """
    out = []
    in_quote = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_quote and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_quote = not in_quote
        elif not in_quote and ch == "?":
            out.append("%s")
        elif ch == "%":
            out.append("%%")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class _PgRow:
    """sqlite3.Row-compatible row supporting dict(row), row['col'], and row[idx]."""

    __slots__ = ("_cols", "_values", "_index")

    def __init__(self, cols, values):
        self._cols = tuple(cols)
        self._values = tuple(values)
        self._index = {col: idx for idx, col in enumerate(self._cols)}

    def keys(self):
        return list(self._cols)

    def __getitem__(self, key):
        if isinstance(key, (int, slice)):
            return self._values[key]
        return self._values[self._index[key]]

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def __repr__(self):
        return repr(dict(zip(self._cols, self._values)))


class _PgCursor:
    """Eagerly-buffered cursor wrapper exposing sqlite3-compatible fetchone/fetchall/lastrowid/rowcount."""

    def __init__(self, raw_cursor, lastrowid=None):
        self._cols = [d[0] for d in (raw_cursor.description or [])]
        self.lastrowid = lastrowid
        self.rowcount = raw_cursor.rowcount
        if self._cols and lastrowid is None:
            self._rows = [_PgRow(self._cols, r) for r in raw_cursor.fetchall()]
        else:
            self._rows = []
        self._pos = 0
        try:
            raw_cursor.close()
        except Exception:
            pass

    def fetchone(self):
        if self._pos >= len(self._rows):
            return None
        row = self._rows[self._pos]
        self._pos += 1
        return row

    def fetchall(self):
        if self._pos >= len(self._rows):
            return []
        rest = self._rows[self._pos:]
        self._pos = len(self._rows)
        return rest


class _PgConnection:
    """Reusable thread-local PostgreSQL connection matching sqlite3 context-manager usage."""

    def __init__(self, raw_conn, pooled=False, url="", readonly=False):
        self._raw = raw_conn
        self._pooled = pooled
        self._url = url
        self._readonly = readonly
        self._slot = "pg_ro_conn" if readonly else "pg_rw_conn"
        self._broken = False

    def _evict(self):
        try:
            self._raw.close()
        except Exception:
            pass
        if self._pooled:
            setattr(_PG_THREAD_LOCAL, self._slot, None)
            setattr(_PG_THREAD_LOCAL, f"{self._slot}_url", None)

    def _reconnect(self):
        if not self._url:
            return
        self._evict()
        fresh = _open_raw_postgres(self._url, autocommit=self._readonly)
        self._raw = fresh
        setattr(_PG_THREAD_LOCAL, self._slot, fresh)
        setattr(_PG_THREAD_LOCAL, f"{self._slot}_url", self._url)
        self._broken = False

    def _run_once(self, sql, params):
        stripped = sql.strip().rstrip(";")
        use_returning = False
        match = _INSERT_TABLE_RE.match(stripped)
        if (
            match
            and match.group(1).lower() in _TABLES_WITH_ID
            and not _RETURNING_RE.search(stripped)
            and not _DO_NOTHING_RE.search(stripped)
        ):
            stripped = f"{stripped} RETURNING id"
            use_returning = True

        pg_sql = _translate_qmark_to_pyformat(stripped)
        raw_cur = self._raw.cursor()
        try:
            if params:
                raw_cur.execute(pg_sql, tuple(params))
            else:
                raw_cur.execute(stripped if "?" not in stripped else pg_sql)

            if use_returning:
                row = raw_cur.fetchone()
                last_id = row[0] if row is not None else None
                return _PgCursor(raw_cur, lastrowid=last_id)
            return _PgCursor(raw_cur)
        except Exception:
            try:
                raw_cur.close()
            except Exception:
                pass
            raise

    def execute(self, sql, params=()):
        try:
            return self._run_once(sql, params)
        except Exception as exc:
            msg = str(exc).lower()
            is_conn_err = (
                exc.__class__.__name__ in ("InterfaceError", "BrokenPipeError", "ConnectionResetError", "OperationalError")
                or any(tok in msg for tok in ("closed", "reset", "eof", "broken pipe", "network", "connection", "terminated"))
            )
            if self._pooled and is_conn_err:
                self._reconnect()
                return self._run_once(sql, params)
            self._broken = True
            raise

    def commit(self):
        if not self._readonly:
            self._raw.commit()

    def rollback(self):
        if not self._readonly:
            try:
                self._raw.rollback()
            except Exception:
                self._broken = True

    def close(self):
        if self._pooled and not self._broken:
            return
        self._evict()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type is not None:
                if not self._readonly:
                    try:
                        self._raw.rollback()
                    except Exception:
                        self._broken = True
            elif not self._readonly:
                self._raw.commit()
        except Exception:
            self._broken = True
        finally:
            if self._broken or not self._pooled:
                self._evict()
        return False


class _SqliteConnection:
    """Thin wrapper that commits on clean exit, rolls back on error, and always closes."""

    def __init__(self, raw_conn):
        self._raw = raw_conn

    def execute(self, sql, params=()):
        return self._raw.execute(sql, params)

    def executescript(self, script):
        return self._raw.executescript(script)

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def close(self):
        self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type is None:
                self._raw.commit()
            else:
                self._raw.rollback()
        finally:
            self._raw.close()
        return False


def _open_raw_postgres(url, autocommit=False):
    # Prefer psycopg v3 (libpq) with prepare_threshold=None for 100% Neon PgBouncer safety & speed.
    try:
        import psycopg

        return psycopg.connect(
            url,
            autocommit=bool(autocommit),
            prepare_threshold=None,
            connect_timeout=15,
        )
    except ImportError:
        import pg8000.dbapi

        parsed = urlparse(url)
        host = parsed.hostname or ""
        port = parsed.port or 5432
        database = (parsed.path or "/neondb").lstrip("/") or "neondb"
        user = unquote(parsed.username or "")
        password = unquote(parsed.password or "")
        qs = parse_qs(parsed.query)
        sslmode = (qs.get("sslmode", [""])[0] or "").lower()

        ssl_context = None
        if sslmode != "disable" and (sslmode in ("require", "verify-ca", "verify-full") or "neon.tech" in host or host not in ("localhost", "127.0.0.1")):
            ssl_context = ssl.create_default_context()

        conn = pg8000.dbapi.connect(
            user=user,
            password=password,
            host=host,
            port=port,
            database=database,
            ssl_context=ssl_context,
            timeout=15,
        )
        conn.autocommit = bool(autocommit)
        return conn


def _connect_postgres(url, readonly=False):
    slot = "pg_ro_conn" if readonly else "pg_rw_conn"
    cached = getattr(_PG_THREAD_LOCAL, slot, None)
    cached_url = getattr(_PG_THREAD_LOCAL, f"{slot}_url", None)
    if cached is not None and cached_url == url:
        return _PgConnection(cached, pooled=True, url=url, readonly=readonly)
    if cached is not None:
        _close_cached_pg_conn(slot)
    raw_conn = _open_raw_postgres(url, autocommit=readonly)
    setattr(_PG_THREAD_LOCAL, slot, raw_conn)
    setattr(_PG_THREAD_LOCAL, f"{slot}_url", url)
    return _PgConnection(raw_conn, pooled=True, url=url, readonly=readonly)


def _ensure_sqlite_column(conn, table, column, col_def):
    """Idempotent SQLite migration helper to add columns without losing data."""
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def _ensure_pg_column(conn, table, column, col_def):
    """Idempotent PostgreSQL migration helper to add columns without losing data."""
    row = conn.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = ? AND column_name = ?
        """,
        (table, column),
    ).fetchone()
    if not row:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {col_def}")


def get_connection(readonly=False):
    """Return a PostgreSQL connection when DATABASE_URL is set, otherwise SQLite."""
    pg_url = get_database_url()
    if pg_url:
        return _connect_postgres(pg_url, readonly=readonly)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    raw = sqlite3.connect(str(DB_PATH), timeout=15)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON;")
    return _SqliteConnection(raw)


def _seed_default_plans(conn, now):
    for plan in DEFAULT_PLANS:
        conn.execute(
            """
            INSERT INTO subscription_plans (
                code, name, daily_price_inr, monthly_price_inr, yearly_price_inr,
                limits_json, features_json, is_active, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT (code) DO NOTHING
            """,
            (
                plan["code"],
                plan["name"],
                plan.get("daily_price_inr", 0),
                plan["monthly_price_inr"],
                plan["yearly_price_inr"],
                json.dumps(plan["limits"]),
                json.dumps(plan["features"]),
                now,
            ),
        )


def _init_postgres_db(now):
    ddl_statements = [
        """
        CREATE TABLE IF NOT EXISTS master_profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            profile_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS job_descriptions (
            id SERIAL PRIMARY KEY,
            title TEXT DEFAULT '',
            company TEXT DEFAULT '',
            raw_text TEXT NOT NULL,
            parsed_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            full_name TEXT DEFAULT '',
            role TEXT DEFAULT 'user',
            is_active INTEGER DEFAULT 1,
            email_verified INTEGER DEFAULT 0,
            verification_code_hash TEXT DEFAULT '',
            verification_expires_at TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS resume_versions (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            version_name TEXT NOT NULL,
            target_job_title TEXT DEFAULT '',
            company TEXT DEFAULT '',
            jd_id INTEGER REFERENCES job_descriptions(id) ON DELETE SET NULL,
            jd_text TEXT DEFAULT '',
            template_key TEXT DEFAULT 'executive',
            accent_key TEXT DEFAULT 'yellow',
            content_json TEXT NOT NULL,
            skill_match_json TEXT DEFAULT '{}',
            ats_report_json TEXT DEFAULT '{}',
            optimization_mode TEXT DEFAULT 'deterministic',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS audit_reports (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            resume_label TEXT NOT NULL,
            resume_source TEXT DEFAULT 'upload',
            resume_version_id INTEGER REFERENCES resume_versions(id) ON DELETE SET NULL,
            resume_text TEXT DEFAULT '',
            parsed_resume_json TEXT DEFAULT '{}',
            jd_id INTEGER REFERENCES job_descriptions(id) ON DELETE SET NULL,
            jd_text TEXT DEFAULT '',
            jd_match_score DOUBLE PRECISION DEFAULT 0,
            ats_score DOUBLE PRECISION DEFAULT 0,
            jd_compatibility_json TEXT DEFAULT '{}',
            ats_validation_json TEXT DEFAULT '{}',
            keyword_analysis_json TEXT DEFAULT '{}',
            issues_json TEXT DEFAULT '[]',
            matched_skills_json TEXT DEFAULT '[]',
            missing_skills_json TEXT DEFAULT '[]',
            recommendations_json TEXT DEFAULT '[]',
            optimized_version_id INTEGER REFERENCES resume_versions(id) ON DELETE SET NULL,
            storage_object_key TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS subscription_plans (
            id SERIAL PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            daily_price_inr INTEGER NOT NULL DEFAULT 0,
            monthly_price_inr INTEGER NOT NULL DEFAULT 0,
            yearly_price_inr INTEGER NOT NULL DEFAULT 0,
            limits_json TEXT NOT NULL DEFAULT '{}',
            features_json TEXT NOT NULL DEFAULT '[]',
            is_active INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS user_subscriptions (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            plan_code TEXT NOT NULL REFERENCES subscription_plans(code),
            status TEXT NOT NULL DEFAULT 'active',
            billing_cycle TEXT NOT NULL DEFAULT 'monthly',
            razorpay_subscription_id TEXT DEFAULT '',
            razorpay_order_id TEXT DEFAULT '',
            razorpay_payment_id TEXT DEFAULT '',
            current_period_end TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS payment_transactions (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            plan_code TEXT NOT NULL,
            billing_cycle TEXT NOT NULL DEFAULT 'monthly',
            amount_inr INTEGER NOT NULL,
            currency TEXT NOT NULL DEFAULT 'INR',
            gateway TEXT NOT NULL DEFAULT 'razorpay',
            razorpay_order_id TEXT UNIQUE,
            razorpay_payment_id TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'created',
            meta_json TEXT DEFAULT '{}',
            admin_email_sent_at TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS payment_webhook_events (
            id SERIAL PRIMARY KEY,
            event_id TEXT NOT NULL UNIQUE,
            event_type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            processed_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS usage_records (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            feature_key TEXT NOT NULL,
            period_ym TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            UNIQUE(user_id, feature_key, period_ym)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS applications (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            company TEXT NOT NULL,
            job_title TEXT NOT NULL,
            job_description TEXT DEFAULT '',
            resume_version_id INTEGER REFERENCES resume_versions(id) ON DELETE SET NULL,
            application_date TEXT DEFAULT '',
            application_url TEXT DEFAULT '',
            interview_date TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Interested',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS interview_sessions (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            role_title TEXT NOT NULL,
            company TEXT DEFAULT '',
            experience_level TEXT DEFAULT 'fresher',
            interview_type TEXT DEFAULT 'technical',
            questions_json TEXT DEFAULT '[]',
            evaluation_json TEXT DEFAULT '{}',
            overall_score DOUBLE PRECISION DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS admin_audit_logs (
            id SERIAL PRIMARY KEY,
            admin_user_id INTEGER,
            action TEXT NOT NULL,
            target TEXT DEFAULT '',
            details_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS user_profiles (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            profile_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS job_analyses (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            jd_id INTEGER REFERENCES job_descriptions(id) ON DELETE SET NULL,
            company TEXT DEFAULT '',
            target_role TEXT DEFAULT '',
            analysis_json TEXT NOT NULL,
            mode TEXT DEFAULT 'deterministic',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ats_analyses (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            resume_version_id INTEGER REFERENCES resume_versions(id) ON DELETE SET NULL,
            jd_id INTEGER REFERENCES job_descriptions(id) ON DELETE SET NULL,
            career_stage TEXT DEFAULT 'fresher',
            overall_score DOUBLE PRECISION DEFAULT 0,
            weights_json TEXT DEFAULT '{}',
            report_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS resume_optimizations (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            resume_version_id INTEGER REFERENCES resume_versions(id) ON DELETE SET NULL,
            jd_id INTEGER REFERENCES job_descriptions(id) ON DELETE SET NULL,
            section TEXT NOT NULL,
            before_json TEXT DEFAULT '{}',
            after_json TEXT DEFAULT '{}',
            mode TEXT DEFAULT 'deterministic',
            blocked_count INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ai_usage (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            provider TEXT NOT NULL,
            model TEXT DEFAULT '',
            endpoint TEXT DEFAULT '',
            prompt_tokens INTEGER DEFAULT 0,
            completion_tokens INTEGER DEFAULT 0,
            status TEXT DEFAULT 'ok',
            latency_ms INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_user_subs_user ON user_subscriptions(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_tx_user ON payment_transactions(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_tx_order ON payment_transactions(razorpay_order_id)",
        "CREATE INDEX IF NOT EXISTS idx_usage_lookup ON usage_records(user_id, feature_key, period_ym)",
        "CREATE INDEX IF NOT EXISTS idx_apps_status ON applications(status)",
        "CREATE INDEX IF NOT EXISTS idx_resume_versions_user ON resume_versions(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_audit_reports_user ON audit_reports(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_job_analyses_user ON job_analyses(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_ats_analyses_user ON ats_analyses(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_resume_opts_user ON resume_optimizations(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_ai_usage_user ON ai_usage(user_id)",
    ]
    with get_connection() as conn:
        for stmt in ddl_statements:
            conn.execute(stmt)
        # Idempotent migrations for pre-existing tables
        _ensure_pg_column(conn, "resume_versions", "user_id", "INTEGER")
        _ensure_pg_column(conn, "audit_reports", "user_id", "INTEGER")
        _ensure_pg_column(conn, "audit_reports", "storage_object_key", "TEXT DEFAULT ''")
        _ensure_pg_column(conn, "user_subscriptions", "razorpay_order_id", "TEXT DEFAULT ''")
        _ensure_pg_column(conn, "user_subscriptions", "razorpay_payment_id", "TEXT DEFAULT ''")
        _ensure_pg_column(conn, "payment_transactions", "admin_email_sent_at", "TEXT DEFAULT ''")
        _ensure_pg_column(conn, "subscription_plans", "daily_price_inr", "INTEGER NOT NULL DEFAULT 0")
        _ensure_pg_column(conn, "users", "email_verified", "INTEGER DEFAULT 0")
        _ensure_pg_column(conn, "users", "verification_code_hash", "TEXT DEFAULT ''")
        _ensure_pg_column(conn, "users", "verification_expires_at", "TEXT DEFAULT ''")
        _seed_default_plans(conn, now)
        conn.commit()


def _init_sqlite_db(now):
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
                storage_object_key TEXT DEFAULT '',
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
                email_verified INTEGER DEFAULT 0,
                verification_code_hash TEXT DEFAULT '',
                verification_expires_at TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS subscription_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                daily_price_inr INTEGER NOT NULL DEFAULT 0,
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
                razorpay_order_id TEXT DEFAULT '',
                razorpay_payment_id TEXT DEFAULT '',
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
                admin_email_sent_at TEXT DEFAULT '',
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

            CREATE TABLE IF NOT EXISTS job_analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                jd_id INTEGER,
                company TEXT DEFAULT '',
                target_role TEXT DEFAULT '',
                analysis_json TEXT NOT NULL,
                mode TEXT DEFAULT 'deterministic',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (jd_id) REFERENCES job_descriptions(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS ats_analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                resume_version_id INTEGER,
                jd_id INTEGER,
                career_stage TEXT DEFAULT 'fresher',
                overall_score REAL DEFAULT 0,
                weights_json TEXT DEFAULT '{}',
                report_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (resume_version_id) REFERENCES resume_versions(id) ON DELETE SET NULL,
                FOREIGN KEY (jd_id) REFERENCES job_descriptions(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS resume_optimizations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                resume_version_id INTEGER,
                jd_id INTEGER,
                section TEXT NOT NULL,
                before_json TEXT DEFAULT '{}',
                after_json TEXT DEFAULT '{}',
                mode TEXT DEFAULT 'deterministic',
                blocked_count INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (resume_version_id) REFERENCES resume_versions(id) ON DELETE SET NULL,
                FOREIGN KEY (jd_id) REFERENCES job_descriptions(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS ai_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                provider TEXT NOT NULL,
                model TEXT DEFAULT '',
                endpoint TEXT DEFAULT '',
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                status TEXT DEFAULT 'ok',
                latency_ms INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_user_subs_user ON user_subscriptions(user_id);
            CREATE INDEX IF NOT EXISTS idx_tx_user ON payment_transactions(user_id);
            CREATE INDEX IF NOT EXISTS idx_tx_order ON payment_transactions(razorpay_order_id);
            CREATE INDEX IF NOT EXISTS idx_usage_lookup ON usage_records(user_id, feature_key, period_ym);
            CREATE INDEX IF NOT EXISTS idx_apps_status ON applications(status);
            CREATE INDEX IF NOT EXISTS idx_job_analyses_user ON job_analyses(user_id);
            CREATE INDEX IF NOT EXISTS idx_ats_analyses_user ON ats_analyses(user_id);
            CREATE INDEX IF NOT EXISTS idx_resume_opts_user ON resume_optimizations(user_id);
            CREATE INDEX IF NOT EXISTS idx_ai_usage_user ON ai_usage(user_id);
            """
        )

        # Safe non-destructive migrations for existing SQLite files
        _ensure_sqlite_column(conn, "resume_versions", "user_id", "INTEGER")
        _ensure_sqlite_column(conn, "audit_reports", "user_id", "INTEGER")
        _ensure_sqlite_column(conn, "audit_reports", "storage_object_key", "TEXT DEFAULT ''")
        _ensure_sqlite_column(conn, "user_subscriptions", "razorpay_order_id", "TEXT DEFAULT ''")
        _ensure_sqlite_column(conn, "user_subscriptions", "razorpay_payment_id", "TEXT DEFAULT ''")
        _ensure_sqlite_column(conn, "payment_transactions", "admin_email_sent_at", "TEXT DEFAULT ''")
        _ensure_sqlite_column(conn, "subscription_plans", "daily_price_inr", "INTEGER NOT NULL DEFAULT 0")
        _ensure_sqlite_column(conn, "users", "email_verified", "INTEGER DEFAULT 0")
        _ensure_sqlite_column(conn, "users", "verification_code_hash", "TEXT DEFAULT ''")
        _ensure_sqlite_column(conn, "users", "verification_expires_at", "TEXT DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_resume_versions_user ON resume_versions(user_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_reports_user ON audit_reports(user_id);")

        _seed_default_plans(conn, now)
        conn.commit()


def _pg_schema_ready(conn):
    """Fast 1-query check so warm/cold starts skip 30 DDL round-trips when schema is up to date."""
    placeholders = ",".join("?" for _ in _REQUIRED_TABLES)
    cnt = conn.execute(
        f"""
        SELECT COUNT(*) FROM information_schema.tables
        WHERE table_schema = current_schema() AND table_name IN ({placeholders})
        """,
        _REQUIRED_TABLES,
    ).fetchone()[0]
    if cnt < len(_REQUIRED_TABLES):
        return False
    col_cnt = conn.execute(
        """
        SELECT COUNT(*) FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND (
            (table_name = 'audit_reports' AND column_name = 'storage_object_key') OR
            (table_name = 'user_subscriptions' AND column_name = 'razorpay_order_id') OR
            (table_name = 'payment_transactions' AND column_name = 'admin_email_sent_at') OR
            (table_name = 'subscription_plans' AND column_name = 'daily_price_inr') OR
            (table_name = 'users' AND column_name = 'email_verified')
          )
        """
    ).fetchone()[0]
    if col_cnt < 5:
        return False
    # Also ensure daily_pass seed row exists
    daily_exists = conn.execute(
        "SELECT 1 FROM subscription_plans WHERE code = 'daily_pass'"
    ).fetchone()
    return daily_exists is not None


def init_db(force=False):
    """Create all tables and seed configurable SaaS plans idempotently."""
    pg_url = get_database_url()
    cache_key = ("postgres", pg_url) if pg_url else ("sqlite", str(DB_PATH))
    if not force and cache_key in _INIT_DONE_KEYS:
        if pg_url or DB_PATH.exists():
            return
    now = datetime.now(timezone.utc).isoformat()
    if pg_url:
        if not force:
            with get_connection(readonly=True) as conn:
                if _pg_schema_ready(conn):
                    _INIT_DONE_KEYS.add(cache_key)
                    return
        _init_postgres_db(now)
    else:
        _init_sqlite_db(now)
    _INIT_DONE_KEYS.add(cache_key)
