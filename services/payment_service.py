"""
PaymentService — Modular payment gateway layer (primary: Razorpay; Stripe-ready).
Security rules enforced:
- API keys strictly from environment variables (never exposed to frontend)
- Order amounts strictly derived from server-side DB plan pricing
- HMAC-SHA256 signature verification using constant-time comparison
- Idempotent webhook event recording & transactional entitlement activation
"""

import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta, timezone
import requests

from db import get_connection, init_db
from services.entitlement_service import EntitlementService


class PaymentError(ValueError):
    """Raised on invalid plan, missing gateway config, or failed verification."""


class PaymentService:
    """Razorpay test/live checkout, verification, webhooks, cancellation & history."""

    @staticmethod
    def get_gateway_status():
        key_id = (os.environ.get("RAZORPAY_KEY_ID") or "").strip()
        key_secret = (os.environ.get("RAZORPAY_KEY_SECRET") or "").strip()
        webhook_secret = (os.environ.get("RAZORPAY_WEBHOOK_SECRET") or "").strip()
        configured = bool(key_id and key_secret)
        mode = "test" if key_id.startswith("rzp_test_") else ("live" if key_id.startswith("rzp_live_") else "unconfigured")
        return {
            "gateway": "razorpay",
            "configured": configured,
            "mode": mode,
            "webhook_configured": bool(webhook_secret),
            "stripe_ready": True,
        }

    @staticmethod
    def create_order(user_id, plan_code, billing_cycle="monthly"):
        init_db()
        plan = EntitlementService.get_plan(plan_code)
        if not plan or not plan["is_active"]:
            raise PaymentError("Selected subscription plan is not available.")
        cycle = "yearly" if billing_cycle == "yearly" else "monthly"
        amount_inr = plan["yearly_price_inr"] if cycle == "yearly" else plan["monthly_price_inr"]
        if amount_inr <= 0:
            raise PaymentError("Free plan does not require a payment order.")

        key_id = (os.environ.get("RAZORPAY_KEY_ID") or "").strip()
        key_secret = (os.environ.get("RAZORPAY_KEY_SECRET") or "").strip()
        if not key_id or not key_secret:
            raise PaymentError(
                "Razorpay credentials (RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET) are not configured on the server yet."
            )

        receipt = f"rc_{user_id}_{plan['code']}_{int(time.time())}"
        resp = requests.post(
            "https://api.razorpay.com/v1/orders",
            auth=(key_id, key_secret),
            json={
                "amount": amount_inr * 100,  # paise
                "currency": "INR",
                "receipt": receipt[:40],
                "notes": {"user_id": str(user_id), "plan_code": plan["code"], "billing_cycle": cycle},
            },
            timeout=15,
        )
        resp.raise_for_status()
        order = resp.json()
        order_id = order["id"]
        now = datetime.now(timezone.utc).isoformat()

        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO payment_transactions (
                    user_id, plan_code, billing_cycle, amount_inr, currency,
                    gateway, razorpay_order_id, status, meta_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, 'INR', 'razorpay', ?, 'created', ?, ?, ?)
                """,
                (int(user_id), plan["code"], cycle, amount_inr, order_id, json.dumps({"receipt": receipt}), now, now),
            )
            conn.commit()

        return {
            "order_id": order_id,
            "amount_paise": amount_inr * 100,
            "amount_inr": amount_inr,
            "currency": "INR",
            "key_id": key_id,  # Public key ID only — NEVER secret!
            "plan_name": plan["name"],
            "plan_code": plan["code"],
            "billing_cycle": cycle,
        }

    @staticmethod
    def verify_signature(order_id, payment_id, signature, secret=None):
        key_secret = secret if secret is not None else (os.environ.get("RAZORPAY_KEY_SECRET") or "").strip()
        if not key_secret or not order_id or not payment_id or not signature:
            return False
        payload = f"{order_id}|{payment_id}".encode("utf-8")
        expected = hmac.new(key_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    @staticmethod
    def verify_and_activate(user_id, order_id, payment_id, signature):
        init_db()
        if not PaymentService.verify_signature(order_id, payment_id, signature):
            raise PaymentError("Invalid payment signature. Transaction rejected.")

        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with get_connection() as conn:
            tx = conn.execute(
                "SELECT * FROM payment_transactions WHERE razorpay_order_id = ? AND user_id = ?",
                (order_id, int(user_id)),
            ).fetchone()
            if not tx:
                raise PaymentError("Payment order not found for this user.")

            # Idempotent: already captured
            if tx["status"] == "captured":
                return {"already_processed": True, "plan_code": tx["plan_code"], "status": "active"}

            days = 365 if tx["billing_cycle"] == "yearly" else 30
            period_end = (now_dt + timedelta(days=days)).isoformat()

            conn.execute(
                """
                UPDATE payment_transactions
                SET razorpay_payment_id = ?, status = 'captured', updated_at = ?
                WHERE id = ?
                """,
                (payment_id, now, tx["id"]),
            )
            conn.execute(
                "UPDATE user_subscriptions SET status = 'expired', updated_at = ? WHERE user_id = ? AND status = 'active'",
                (now, int(user_id)),
            )
            conn.execute(
                """
                INSERT INTO user_subscriptions (
                    user_id, plan_code, status, billing_cycle, current_period_end, created_at, updated_at
                )
                VALUES (?, ?, 'active', ?, ?, ?, ?)
                """,
                (int(user_id), tx["plan_code"], tx["billing_cycle"], period_end, now, now),
            )
            conn.commit()
        return {"activated": True, "plan_code": tx["plan_code"], "current_period_end": period_end}

    @staticmethod
    def handle_webhook(raw_body_bytes, signature_header, event_id=""):
        init_db()
        webhook_secret = (os.environ.get("RAZORPAY_WEBHOOK_SECRET") or "").strip()
        if not webhook_secret:
            raise PaymentError("Webhook secret is not configured.")
        expected = hmac.new(webhook_secret.encode("utf-8"), raw_body_bytes, hashlib.sha256).hexdigest()
        if not signature_header or not hmac.compare_digest(expected, signature_header):
            raise PaymentError("Invalid webhook signature.")

        payload = json.loads(raw_body_bytes.decode("utf-8"))
        event_type = payload.get("event", "")
        ev_id = event_id or hashlib.sha256(raw_body_bytes).hexdigest()[:40]
        now = datetime.now(timezone.utc).isoformat()

        with get_connection() as conn:
            # Idempotency check
            dup = conn.execute("SELECT id FROM payment_webhook_events WHERE event_id = ?", (ev_id,)).fetchone()
            if dup:
                return {"idempotent_duplicate": True, "event_id": ev_id}

            conn.execute(
                "INSERT INTO payment_webhook_events (event_id, event_type, payload_json, processed_at) VALUES (?, ?, ?, ?)",
                (ev_id, event_type, json.dumps(payload), now),
            )

            entity = (((payload.get("payload") or {}).get("payment") or {}).get("entity")) or {}
            order_id = entity.get("order_id", "")
            payment_id = entity.get("id", "")

            if event_type == "payment.captured" and order_id:
                conn.execute(
                    "UPDATE payment_transactions SET razorpay_payment_id = ?, status = 'captured', updated_at = ? WHERE razorpay_order_id = ?",
                    (payment_id, now, order_id),
                )
            elif event_type == "payment.failed" and order_id:
                conn.execute(
                    "UPDATE payment_transactions SET status = 'failed', updated_at = ? WHERE razorpay_order_id = ? AND status != 'captured'",
                    (now, order_id),
                )
            elif event_type == "refund.processed" and payment_id:
                conn.execute(
                    "UPDATE payment_transactions SET status = 'refunded', updated_at = ? WHERE razorpay_payment_id = ?",
                    (now, payment_id),
                )
            conn.commit()
        return {"processed": True, "event_id": ev_id, "event_type": event_type}

    @staticmethod
    def cancel_subscription(user_id):
        init_db()
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            conn.execute(
                "UPDATE user_subscriptions SET status = 'cancelled', updated_at = ? WHERE user_id = ? AND status = 'active' AND plan_code != 'free'",
                (now, int(user_id)),
            )
            conn.execute(
                """
                INSERT INTO user_subscriptions (user_id, plan_code, status, billing_cycle, created_at, updated_at)
                VALUES (?, 'free', 'active', 'monthly', ?, ?)
                """,
                (int(user_id), now, now),
            )
            conn.commit()
        return EntitlementService.get_active_subscription(user_id)

    @staticmethod
    def get_billing_history(user_id):
        init_db()
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT plan_code, billing_cycle, amount_inr, currency, gateway, razorpay_order_id, razorpay_payment_id, status, created_at FROM payment_transactions WHERE user_id = ? ORDER BY id DESC",
                (int(user_id),),
            ).fetchall()
        return [dict(r) for r in rows]
