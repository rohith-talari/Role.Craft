"""
AdminAnalyticsService — Aggregated platform metrics (users, revenue, plans,
product usage, AI & gateway health) without exposing private user resumes.
"""

from db import get_connection, init_db
from services.ai_client import get_ai_status
from services.payment_service import PaymentService


class AdminAnalyticsService:
    """Provides privacy-preserving aggregated SaaS analytics for admins."""

    @staticmethod
    def get_overview():
        init_db()
        with get_connection() as conn:
            total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            active_users = conn.execute("SELECT COUNT(*) FROM users WHERE is_active = 1").fetchone()[0]
            total_revenue = conn.execute("SELECT COALESCE(SUM(amount_inr), 0) FROM payment_transactions WHERE status = 'captured'").fetchone()[0]
            failed_payments = conn.execute("SELECT COUNT(*) FROM payment_transactions WHERE status = 'failed'").fetchone()[0]
            refunded_payments = conn.execute("SELECT COUNT(*) FROM payment_transactions WHERE status = 'refunded'").fetchone()[0]
            plan_dist_rows = conn.execute(
                "SELECT plan_code, COUNT(*) AS cnt FROM user_subscriptions WHERE status = 'active' GROUP BY plan_code"
            ).fetchall()
            resume_versions_cnt = conn.execute("SELECT COUNT(*) FROM resume_versions").fetchone()[0]
            jd_analyses_cnt = conn.execute("SELECT COUNT(*) FROM job_descriptions").fetchone()[0]
            audits_cnt = conn.execute("SELECT COUNT(*) FROM audit_reports").fetchone()[0]
            interviews_cnt = conn.execute("SELECT COUNT(*) FROM interview_sessions").fetchone()[0]
            apps_cnt = conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
            recent_txs = conn.execute(
                "SELECT id, plan_code, billing_cycle, amount_inr, razorpay_order_id, razorpay_payment_id, status, created_at FROM payment_transactions ORDER BY id DESC LIMIT 15"
            ).fetchall()

        return {
            "users": {"total": total_users, "active": active_users},
            "revenue": {
                "total_inr": total_revenue,
                "failed_payments": failed_payments,
                "refunded_payments": refunded_payments,
                "plan_distribution": {r["plan_code"]: r["cnt"] for r in plan_dist_rows},
            },
            "product": {
                "resume_versions": resume_versions_cnt,
                "jd_analyses": jd_analyses_cnt,
                "audit_reports": audits_cnt,
                "interview_sessions": interviews_cnt,
                "applications": apps_cnt,
            },
            "recent_transactions": [dict(r) for r in recent_txs],
            "ai_status": get_ai_status(),
            "payment_status": PaymentService.get_gateway_status(),
        }
