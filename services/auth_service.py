"""
AuthService — Secure user registration, login, password hashing (Werkzeug),
role-based access control, account deletion, and GDPR-style JSON data export.
"""

import json
import os
import re
from datetime import datetime, timezone
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_connection, init_db

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


class AuthError(ValueError):
    """Raised on validation or authentication failure."""


def _sanitize_user(row):
    if not row:
        return None
    return {
        "id": row["id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "role": row["role"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


class AuthService:
    """User account & RBAC management service."""

    @staticmethod
    def register(email, password, full_name=""):
        init_db()
        clean_email = (email or "").strip().lower()
        clean_name = (full_name or "").strip()[:100]
        if not EMAIL_RE.match(clean_email):
            raise AuthError("Enter a valid email address.")
        if not password or len(password) < 8:
            raise AuthError("Password must be at least 8 characters long.")

        admin_email = (os.environ.get("ROLECRAFT_ADMIN_EMAIL") or "").strip().lower()
        role = "admin" if (admin_email and clean_email == admin_email) else "user"
        now = datetime.now(timezone.utc).isoformat()
        pw_hash = generate_password_hash(password)

        with get_connection() as conn:
            existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
            if existing:
                raise AuthError("An account with this email already exists.")
            cur = conn.execute(
                """
                INSERT INTO users (email, password_hash, full_name, role, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, 1, ?, ?)
                """,
                (clean_email, pw_hash, clean_name, role, now, now),
            )
            user_id = cur.lastrowid
            # Assign default Free Plan subscription
            conn.execute(
                """
                INSERT INTO user_subscriptions (user_id, plan_code, status, billing_cycle, created_at, updated_at)
                VALUES (?, 'free', 'active', 'monthly', ?, ?)
                """,
                (user_id, now, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _sanitize_user(row)

    @staticmethod
    def authenticate(email, password):
        init_db()
        clean_email = (email or "").strip().lower()
        if not clean_email or not password:
            raise AuthError("Email and password are required.")
        with get_connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
        if not row or not row["is_active"] or not check_password_hash(row["password_hash"], password):
            raise AuthError("Invalid email or password.")
        return _sanitize_user(row)

    @staticmethod
    def get_by_id(user_id):
        if not user_id:
            return None
        init_db()
        with get_connection(readonly=True) as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        return _sanitize_user(row) if (row and row["is_active"]) else None

    @staticmethod
    def export_user_data(user_id):
        init_db()
        uid = int(user_id)
        with get_connection() as conn:
            user = conn.execute("SELECT id, email, full_name, role, created_at FROM users WHERE id = ?", (uid,)).fetchone()
            profile_row = conn.execute("SELECT profile_json, updated_at FROM user_profiles WHERE user_id = ?", (uid,)).fetchone()
            resumes = conn.execute("SELECT id, version_name, target_job_title, company, template_key, optimization_mode, created_at, updated_at FROM resume_versions WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchall()
            audits = conn.execute("SELECT id, resume_label, jd_match_score, ats_score, created_at FROM audit_reports WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchall()
            subs = conn.execute("SELECT plan_code, status, billing_cycle, razorpay_order_id, razorpay_payment_id, current_period_end, created_at FROM user_subscriptions WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchall()
            txs = conn.execute("SELECT plan_code, billing_cycle, amount_inr, currency, gateway, razorpay_order_id, razorpay_payment_id, status, created_at FROM payment_transactions WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchall()
            apps = conn.execute("SELECT company, job_title, status, application_date, notes, created_at FROM applications WHERE user_id = ?", (uid,)).fetchall()
            usage = conn.execute("SELECT feature_key, period_ym, count FROM usage_records WHERE user_id = ?", (uid,)).fetchall()
        return {
            "user": dict(user) if user else None,
            "master_profile": json.loads(profile_row["profile_json"]) if profile_row else None,
            "resume_history": [dict(r) for r in resumes],
            "audit_history": [dict(r) for r in audits],
            "subscriptions": [dict(r) for r in subs],
            "payment_history": [dict(r) for r in txs],
            "applications": [dict(r) for r in apps],
            "usage": [dict(r) for r in usage],
            "exported_at": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def delete_account(user_id):
        init_db()
        uid = int(user_id)
        object_keys = []
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT storage_object_key FROM audit_reports WHERE user_id = ? AND storage_object_key IS NOT NULL AND storage_object_key != ''",
                (uid,),
            ).fetchall()
            object_keys = [r["storage_object_key"] for r in rows]
            cur = conn.execute("DELETE FROM users WHERE id = ?", (uid,))
            conn.commit()
            deleted = cur.rowcount > 0
        if deleted and object_keys:
            try:
                from services.object_storage_service import ObjectStorageService
                if ObjectStorageService.is_configured():
                    for key in object_keys:
                        try:
                            ObjectStorageService.delete_object(key)
                        except Exception:
                            pass
            except Exception:
                pass
        return deleted
