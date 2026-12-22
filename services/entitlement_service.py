"""
EntitlementService & UsageTrackingService — Centralized subscription plan lookup,
configurable pricing (daily/monthly/yearly), automatic expiry enforcement,
server-side entitlement checks, and usage metering.
"""

import json
import os
import time
from datetime import datetime, timezone
from db import get_connection, get_database_url, init_db


def is_payments_enabled():
    """Single feature flag controlling plans, quotas, and Razorpay checkout.
    Defaults to False while the site is in development/open-beta stage.
    Set PAYMENTS_ENABLED=true in Vercel env vars to re-activate all plans cleanly.
    """
    return str(os.environ.get("PAYMENTS_ENABLED") or "false").strip().lower() in ("1", "true", "yes", "on")

_PLAN_CACHE = {"key": None, "expires": 0.0, "plans": []}
_PLAN_CACHE_TTL_SECONDS = 60.0

_FEATURE_LABELS = {
    "resume_generations": "resume optimizations",
    "jd_analyses": "JD analyses",
    "ats_audits": "ATS audits",
    "project_enhancements": "project enhancements",
    "truth_checks": "Resume Truth checks",
    "linkedin_analyses": "LinkedIn optimizations",
    "github_analyses": "GitHub analyses",
    "interview_sessions": "interview simulator sessions",
    "career_gap_analyses": "career gap analyses",
    "saved_resumes": "saved resume versions",
    "applications": "tracked applications",
}

_COUNT_BASED_FEATURES = {"saved_resumes", "applications"}


def invalidate_plan_cache():
    _PLAN_CACHE["key"] = None
    _PLAN_CACHE["expires"] = 0.0
    _PLAN_CACHE["plans"] = []


def _current_period_ym():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _plan_sort_key(plan):
    daily = int(plan.get("daily_price_inr") or 0)
    monthly = int(plan.get("monthly_price_inr") or 0)
    if daily == 0 and monthly == 0:
        return (0, 0)
    if daily > 0 and monthly == 0:
        return (1, daily)
    return (2, monthly)


def _plan_row_to_dict(row):
    if not row:
        return None
    keys = set(row.keys())
    return {
        "id": row["id"],
        "code": row["code"],
        "name": row["name"],
        "daily_price_inr": int(row["daily_price_inr"] or 0) if "daily_price_inr" in keys else 0,
        "monthly_price_inr": int(row["monthly_price_inr"]),
        "yearly_price_inr": int(row["yearly_price_inr"]),
        "limits": json.loads(row["limits_json"] or "{}"),
        "features": json.loads(row["features_json"] or "[]"),
        "is_active": bool(row["is_active"]),
        "updated_at": row["updated_at"],
    }


def _load_all_plans_cached():
    now_mono = time.monotonic()
    db_key = get_database_url() or "sqlite"
    if _PLAN_CACHE["key"] == db_key and _PLAN_CACHE["expires"] > now_mono and _PLAN_CACHE["plans"]:
        return _PLAN_CACHE["plans"]
    init_db()
    with get_connection(readonly=True) as conn:
        rows = conn.execute("SELECT * FROM subscription_plans").fetchall()
    plans = sorted((_plan_row_to_dict(r) for r in rows), key=_plan_sort_key)
    _PLAN_CACHE["key"] = db_key
    _PLAN_CACHE["expires"] = now_mono + _PLAN_CACHE_TTL_SECONDS
    _PLAN_CACHE["plans"] = plans
    return plans


def _is_period_expired(period_end_iso):
    if not period_end_iso:
        return False
    try:
        dt = datetime.fromisoformat(str(period_end_iso).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt <= datetime.now(timezone.utc)
    except (TypeError, ValueError):
        return False


def _get_live_count(conn, user_id, feature_key):
    if feature_key == "saved_resumes":
        return int(conn.execute("SELECT COUNT(*) FROM resume_versions WHERE user_id = ?", (int(user_id),)).fetchone()[0])
    if feature_key == "applications":
        return int(conn.execute("SELECT COUNT(*) FROM applications WHERE user_id = ?", (int(user_id),)).fetchone()[0])
    return 0


class EntitlementService:
    """Manages configurable plans, user subscriptions, expiry, and strict usage checks."""

    @staticmethod
    def list_plans(active_only=True):
        plans = _load_all_plans_cached()
        if active_only:
            return [p for p in plans if p["is_active"]]
        return list(plans)

    @staticmethod
    def get_plan(code):
        target = str(code or "").strip().lower()
        for p in _load_all_plans_cached():
            if p["code"] == target:
                return p
        return None

    @staticmethod
    def update_plan(code, monthly_price_inr=None, yearly_price_inr=None, daily_price_inr=None, limits=None, features=None, admin_user_id=None):
        init_db()
        plan = EntitlementService.get_plan(code)
        if not plan:
            raise ValueError(f"Unknown plan: {code}")
        now = datetime.now(timezone.utc).isoformat()
        new_daily = int(daily_price_inr) if daily_price_inr is not None else plan.get("daily_price_inr", 0)
        new_monthly = int(monthly_price_inr) if monthly_price_inr is not None else plan["monthly_price_inr"]
        new_yearly = int(yearly_price_inr) if yearly_price_inr is not None else plan["yearly_price_inr"]
        new_limits = limits if isinstance(limits, dict) else plan["limits"]
        new_features = features if isinstance(features, list) else plan["features"]

        if new_daily < 0 or new_monthly < 0 or new_yearly < 0:
            raise ValueError("Prices cannot be negative.")

        with get_connection() as conn:
            conn.execute(
                """
                UPDATE subscription_plans
                SET daily_price_inr = ?, monthly_price_inr = ?, yearly_price_inr = ?,
                    limits_json = ?, features_json = ?, updated_at = ?
                WHERE code = ?
                """,
                (new_daily, new_monthly, new_yearly, json.dumps(new_limits), json.dumps(new_features), now, plan["code"]),
            )
            conn.execute(
                """
                INSERT INTO admin_audit_logs (admin_user_id, action, target, details_json, created_at)
                VALUES (?, 'update_plan', ?, ?, ?)
                """,
                (admin_user_id, plan["code"], json.dumps({"daily": new_daily, "monthly": new_monthly, "yearly": new_yearly}), now),
            )
            conn.commit()
        invalidate_plan_cache()
        return EntitlementService.get_plan(plan["code"])

    @staticmethod
    def get_active_subscription(user_id):
        init_db()
        if not user_id:
            free_plan = EntitlementService.get_plan("free")
            return {"plan_code": "free", "status": "active", "billing_cycle": "monthly", "current_period_end": "", "plan": free_plan}
        with get_connection(readonly=True) as conn:
            row = conn.execute(
                """
                SELECT * FROM user_subscriptions
                WHERE user_id = ? AND status = 'active'
                ORDER BY id DESC LIMIT 1
                """,
                (int(user_id),),
            ).fetchone()
            last_expired = None
            if not row or row["plan_code"] == "free":
                last_expired = conn.execute(
                    """
                    SELECT plan_code FROM user_subscriptions
                    WHERE user_id = ? AND status = 'expired' AND plan_code != 'free'
                    ORDER BY id DESC LIMIT 1
                    """,
                    (int(user_id),),
                ).fetchone()
        if not row:
            free_plan = EntitlementService.get_plan("free")
            out = {"plan_code": "free", "status": "active", "billing_cycle": "monthly", "current_period_end": "", "plan": free_plan}
            if last_expired:
                out["expired_plan_code"] = last_expired["plan_code"]
            return out

        # Automatically expire time-limited subscriptions (e.g. Daily Pass after 24h)
        if row["plan_code"] != "free" and _is_period_expired(row["current_period_end"]):
            try:
                now_iso = datetime.now(timezone.utc).isoformat()
                with get_connection() as wconn:
                    wconn.execute(
                        "UPDATE user_subscriptions SET status = 'expired', updated_at = ? WHERE id = ?",
                        (now_iso, row["id"]),
                    )
                    wconn.commit()
            except Exception:
                pass
            free_plan = EntitlementService.get_plan("free")
            return {
                "plan_code": "free",
                "status": "active",
                "billing_cycle": "monthly",
                "current_period_end": "",
                "expired_plan_code": row["plan_code"],
                "plan": free_plan,
            }

        plan = EntitlementService.get_plan(row["plan_code"]) or EntitlementService.get_plan("free")
        return {
            "id": row["id"],
            "plan_code": row["plan_code"],
            "status": row["status"],
            "billing_cycle": row["billing_cycle"],
            "current_period_end": row["current_period_end"],
            "razorpay_subscription_id": row["razorpay_subscription_id"],
            "razorpay_order_id": row["razorpay_order_id"],
            "razorpay_payment_id": row["razorpay_payment_id"],
            "plan": plan,
        }

    @staticmethod
    def get_usage_summary(user_id):
        init_db()
        sub = EntitlementService.get_active_subscription(user_id)
        limits = (sub.get("plan") or {}).get("limits") or {}
        period = _current_period_ym()
        counts = {}
        live_counts = {}
        if user_id:
            with get_connection(readonly=True) as conn:
                rows = conn.execute(
                    "SELECT feature_key, count FROM usage_records WHERE user_id = ? AND period_ym = ?",
                    (int(user_id), period),
                ).fetchall()
                counts = {r["feature_key"]: int(r["count"]) for r in rows}
                for fk in _COUNT_BASED_FEATURES:
                    if fk in limits:
                        live_counts[fk] = _get_live_count(conn, user_id, fk)

        summary = {}
        for feat, limit in limits.items():
            used = live_counts[feat] if feat in live_counts else counts.get(feat, 0)
            summary[feat] = {
                "used": used,
                "limit": int(limit),
                "remaining": max(0, int(limit) - used),
                "exhausted": used >= int(limit),
            }
        return {"period": period, "plan_code": sub["plan_code"], "usage": summary}

    @staticmethod
    def check_entitlement(user_id, feature_key):
        """Return (allowed: bool, info_dict) strictly from server-side DB state.
        When PAYMENTS_ENABLED is false, all features remain open with zero limits.
        """
        if not is_payments_enabled():
            return True, {
                "plan_code": "open_beta",
                "plan_name": "Open Beta",
                "feature": feature_key,
                "limit": 999999,
                "used": 0,
                "remaining": 999999,
                "payments_enabled": False,
            }
        sub = EntitlementService.get_active_subscription(user_id)
        plan = sub.get("plan") or {}
        plan_name = plan.get("name") or sub["plan_code"].replace("_", " ").title()
        limits = plan.get("limits") or {}
        limit = int(limits.get(feature_key, 0))
        label = _FEATURE_LABELS.get(feature_key, feature_key.replace("_", " "))

        # Keep signed-out demo sessions usable for non-account trials unless blocked
        if not user_id:
            return True, {"plan_code": "free", "plan_name": "Free Plan", "feature": feature_key, "limit": limit, "used": 0, "remaining": max(0, limit)}

        if limit <= 0:
            return False, {
                "reason": f"{plan_name} does not include {label}. Upgrade to Daily Pass (₹50/day), Pro (₹199/mo), or Career Elite (₹399/mo) to unlock it.",
                "plan_code": sub["plan_code"],
                "plan_name": plan_name,
                "feature": feature_key,
                "limit": 0,
                "used": 0,
                "upgrade_required": True,
                "upgrade_url": "/pricing",
            }

        with get_connection(readonly=True) as conn:
            if feature_key in _COUNT_BASED_FEATURES:
                used = _get_live_count(conn, user_id, feature_key)
            else:
                period = _current_period_ym()
                row = conn.execute(
                    "SELECT count FROM usage_records WHERE user_id = ? AND feature_key = ? AND period_ym = ?",
                    (int(user_id), feature_key, period),
                ).fetchone()
                used = int(row["count"]) if row else 0

        if used >= limit:
            expired_note = " Your previous pass expired." if sub.get("expired_plan_code") else ""
            return False, {
                "reason": f"You reached your {plan_name} limit for {label} ({used}/{limit}).{expired_note} Upgrade to Daily Pass (₹50/day), Pro (₹199/mo), or Career Elite (₹399/mo) to continue.",
                "plan_code": sub["plan_code"],
                "plan_name": plan_name,
                "feature": feature_key,
                "limit": limit,
                "used": used,
                "upgrade_required": True,
                "upgrade_url": "/pricing",
            }

        return True, {
            "plan_code": sub["plan_code"],
            "plan_name": plan_name,
            "feature": feature_key,
            "limit": limit,
            "used": used,
            "remaining": limit - used,
        }

    @staticmethod
    def record_usage(user_id, feature_key):
        """Increment usage ONLY after a feature call succeeds (skip count-based tables)."""
        if not user_id or feature_key in _COUNT_BASED_FEATURES:
            return
        init_db()
        period = _current_period_ym()
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO usage_records (user_id, feature_key, period_ym, count, updated_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(user_id, feature_key, period_ym) DO UPDATE SET
                    count = usage_records.count + 1,
                    updated_at = excluded.updated_at
                """,
                (int(user_id), feature_key, period, now),
            )
            conn.commit()
