"""
EntitlementService & UsageTrackingService — Centralized subscription plan lookup,
configurable pricing, server-side entitlement checks, and monthly usage metering.
"""

import json
import time
from datetime import datetime, timezone
from db import get_connection, get_database_url, init_db

_PLAN_CACHE = {"key": None, "expires": 0.0, "plans": []}
_PLAN_CACHE_TTL_SECONDS = 60.0


def invalidate_plan_cache():
    _PLAN_CACHE["key"] = None
    _PLAN_CACHE["expires"] = 0.0
    _PLAN_CACHE["plans"] = []


def _load_all_plans_cached():
    now_mono = time.monotonic()
    db_key = get_database_url() or "sqlite"
    if _PLAN_CACHE["key"] == db_key and _PLAN_CACHE["expires"] > now_mono and _PLAN_CACHE["plans"]:
        return _PLAN_CACHE["plans"]
    init_db()
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM subscription_plans ORDER BY monthly_price_inr ASC").fetchall()
    plans = [_plan_row_to_dict(r) for r in rows]
    _PLAN_CACHE["key"] = db_key
    _PLAN_CACHE["expires"] = now_mono + _PLAN_CACHE_TTL_SECONDS
    _PLAN_CACHE["plans"] = plans
    return plans


def _current_period_ym():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _plan_row_to_dict(row):
    if not row:
        return None
    return {
        "id": row["id"],
        "code": row["code"],
        "name": row["name"],
        "monthly_price_inr": int(row["monthly_price_inr"]),
        "yearly_price_inr": int(row["yearly_price_inr"]),
        "limits": json.loads(row["limits_json"] or "{}"),
        "features": json.loads(row["features_json"] or "[]"),
        "is_active": bool(row["is_active"]),
        "updated_at": row["updated_at"],
    }


class EntitlementService:
    """Manages configurable plans, user subscriptions, and strict usage checks."""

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
    def update_plan(code, monthly_price_inr=None, yearly_price_inr=None, limits=None, features=None, admin_user_id=None):
        init_db()
        plan = EntitlementService.get_plan(code)
        if not plan:
            raise ValueError(f"Unknown plan: {code}")
        now = datetime.now(timezone.utc).isoformat()
        new_monthly = int(monthly_price_inr) if monthly_price_inr is not None else plan["monthly_price_inr"]
        new_yearly = int(yearly_price_inr) if yearly_price_inr is not None else plan["yearly_price_inr"]
        new_limits = limits if isinstance(limits, dict) else plan["limits"]
        new_features = features if isinstance(features, list) else plan["features"]

        if new_monthly < 0 or new_yearly < 0:
            raise ValueError("Prices cannot be negative.")

        with get_connection() as conn:
            conn.execute(
                """
                UPDATE subscription_plans
                SET monthly_price_inr = ?, yearly_price_inr = ?, limits_json = ?, features_json = ?, updated_at = ?
                WHERE code = ?
                """,
                (new_monthly, new_yearly, json.dumps(new_limits), json.dumps(new_features), now, plan["code"]),
            )
            conn.execute(
                """
                INSERT INTO admin_audit_logs (admin_user_id, action, target, details_json, created_at)
                VALUES (?, 'update_plan', ?, ?, ?)
                """,
                (admin_user_id, plan["code"], json.dumps({"monthly": new_monthly, "yearly": new_yearly}), now),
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
        if not row:
            free_plan = EntitlementService.get_plan("free")
            return {"plan_code": "free", "status": "active", "billing_cycle": "monthly", "current_period_end": "", "plan": free_plan}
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
        if user_id:
            with get_connection(readonly=True) as conn:
                rows = conn.execute(
                    "SELECT feature_key, count FROM usage_records WHERE user_id = ? AND period_ym = ?",
                    (int(user_id), period),
                ).fetchall()
            counts = {r["feature_key"]: int(r["count"]) for r in rows}

        summary = {}
        for feat, limit in limits.items():
            used = counts.get(feat, 0)
            summary[feat] = {"used": used, "limit": int(limit), "remaining": max(0, int(limit) - used)}
        return {"period": period, "plan_code": sub["plan_code"], "usage": summary}

    @staticmethod
    def check_entitlement(user_id, feature_key):
        """Return (allowed: bool, info_dict) strictly from server-side DB state."""
        sub = EntitlementService.get_active_subscription(user_id)
        limits = (sub.get("plan") or {}).get("limits") or {}
        limit = int(limits.get(feature_key, 0))
        if limit <= 0:
            return False, {
                "reason": f"'{feature_key}' requires an upgraded plan (Pro or Career Elite).",
                "plan_code": sub["plan_code"],
                "limit": 0,
                "used": 0,
            }
        if not user_id:
            return True, {"plan_code": "free", "limit": limit, "used": 0, "remaining": limit}

        period = _current_period_ym()
        with get_connection() as conn:
            row = conn.execute(
                "SELECT count FROM usage_records WHERE user_id = ? AND feature_key = ? AND period_ym = ?",
                (int(user_id), feature_key, period),
            ).fetchone()
        used = int(row["count"]) if row else 0
        if used >= limit:
            return False, {
                "reason": f"Monthly limit reached for {feature_key} ({used}/{limit}). Upgrade your plan for more.",
                "plan_code": sub["plan_code"],
                "limit": limit,
                "used": used,
            }
        return True, {"plan_code": sub["plan_code"], "limit": limit, "used": used, "remaining": limit - used}

    @staticmethod
    def record_usage(user_id, feature_key):
        """Increment usage ONLY after a feature call succeeds."""
        if not user_id:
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
                    count = count + 1,
                    updated_at = excluded.updated_at
                """,
                (int(user_id), feature_key, period, now),
            )
            conn.commit()
