"""
NotificationService — Backend-only internal payment notification dispatcher.

SECURITY & PRIVACY RULES:
- Never expose recipient address, delivery status, or provider config to the frontend.
- Reads credentials strictly from environment variables (never hardcoded secrets).
- Supports Resend HTTPS API (RESEND_API_KEY) and standard SMTP (e.g., Gmail App Password).
- Failures never block or roll back a verified payment or subscription activation.
"""

import html
import json
import os
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests

from db import get_connection, init_db

_DEFAULT_ADMIN_NOTIFY_EMAIL = "talarirohith001@gmail.com"
_IST_OFFSET = timezone(timedelta(hours=5, minutes=30))


def _format_timestamps(iso_ts):
    try:
        dt = datetime.fromisoformat(str(iso_ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        dt = datetime.now(timezone.utc)
    utc_str = dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    ist_str = dt.astimezone(_IST_OFFSET).strftime("%Y-%m-%d %H:%M:%S IST")
    return ist_str, utc_str


def _build_payment_email(details):
    order_id = str(details.get("order_id") or "N/A")
    payment_id = str(details.get("transaction_id") or details.get("payment_id") or "N/A")
    amount_inr = details.get("amount_inr", 0)
    currency = str(details.get("currency") or "INR")
    plan_name = str(details.get("plan_name") or details.get("plan_code") or "Subscription")
    plan_code = str(details.get("plan_code") or "")
    billing_cycle = str(details.get("billing_cycle") or "monthly").title()
    status = str(details.get("status") or "captured")
    gateway = str(details.get("gateway") or "razorpay")
    receipt = str(details.get("receipt") or "N/A")
    period_end = str(details.get("current_period_end") or "N/A")
    ist_time, utc_time = _format_timestamps(details.get("paid_at"))

    user_id = str(details.get("user_id") or "N/A")
    user_name = str(details.get("user_name") or "").strip() or "Not provided"
    user_email = str(details.get("user_email") or "N/A")
    user_role = str(details.get("user_role") or "user")
    user_created = str(details.get("user_created_at") or "N/A")

    period_end_ist = "N/A"
    if period_end != "N/A":
        period_end_ist, _ = _format_timestamps(period_end)

    subject = f"Rolecraft Payment Received — {plan_name} (INR {amount_inr}) | {order_id}"

    plain_body = "\n".join([
        "New Rolecraft Subscription Payment Received",
        "=" * 46,
        "",
        "PAYMENT DETAILS",
        f"Transaction ID : {payment_id}",
        f"Order ID       : {order_id}",
        f"Receipt        : {receipt}",
        f"Amount Paid    : {currency} {amount_inr} (Rs. {amount_inr})",
        f"Status         : {status}",
        f"Gateway        : {gateway}",
        f"Date & Time IST: {ist_time}",
        f"Date & Time UTC: {utc_time}",
        "",
        "USER & ROLECRAFT ACCOUNT DETAILS",
        f"User Name      : {user_name}",
        f"Account ID     : {user_id}",
        f"Account Email  : {user_email}",
        f"Account Role   : {user_role}",
        f"Account Created: {user_created}",
        f"Plan           : {plan_name} ({plan_code})",
        f"Billing Cycle  : {billing_cycle}",
        f"Valid Until    : {period_end_ist}",
        "",
        "--",
        "Automated internal notification from Rolecraft backend.",
    ])

    rows = [
        ("Transaction ID", payment_id),
        ("Order ID", order_id),
        ("Receipt", receipt),
        ("Amount Paid", f"₹{amount_inr} {currency}"),
        ("Payment Status", status),
        ("Gateway", gateway),
        ("Date & Time (IST)", ist_time),
        ("Date & Time (UTC)", utc_time),
        ("User Name", user_name),
        ("Rolecraft Account ID", user_id),
        ("Rolecraft Account Email", user_email),
        ("Account Role", user_role),
        ("Account Created", user_created),
        ("Subscription Plan", f"{plan_name} ({plan_code})"),
        ("Billing Cycle", billing_cycle),
        ("Subscription Valid Until", period_end_ist),
    ]
    tr_html = "".join(
        f'<tr>'
        f'<td style="padding:8px 12px;border:1px solid #222;background:#f4f4f4;font-weight:700;">{html.escape(label)}</td>'
        f'<td style="padding:8px 12px;border:1px solid #222;font-family:monospace;">{html.escape(val)}</td>'
        f'</tr>'
        for label, val in rows
    )
    html_body = (
        '<div style="font-family:Arial,sans-serif;color:#111;max-width:620px;">'
        '<h2 style="margin:0 0 12px;padding:12px 14px;background:#FFD23F;border:3px solid #000;">'
        'Rolecraft Payment Notification</h2>'
        '<p style="margin:0 0 12px;">A subscription payment has been verified and saved.</p>'
        f'<table style="border-collapse:collapse;width:100%;font-size:13px;">{tr_html}</table>'
        '<p style="margin:14px 0 0;font-size:11px;color:#555;">'
        'Automated backend-only notification from Rolecraft.</p>'
        '</div>'
    )
    return subject, plain_body, html_body


def _get_resend_api_key():
    for name in ("RESEND_API_KEY", "RESEND_VERIFICATION_KEY", "RESEND_KEY"):
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    return ""


def _send_via_resend(to_email, subject, plain_body, html_body, sender_name="Rolecraft"):
    api_key = _get_resend_api_key()
    if not api_key:
        return None
    from_email = (os.environ.get("RESEND_FROM_EMAIL") or f"{sender_name} <onboarding@resend.dev>").strip()
    resp = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "from": from_email,
            "to": [to_email],
            "subject": subject,
            "text": plain_body,
            "html": html_body,
        },
        timeout=12,
    )
    if resp.status_code == 401:
        raise RuntimeError("Resend rejected the API key (HTTP 401). Check RESEND_API_KEY.")
    if resp.status_code == 403:
        raise RuntimeError(
            "Resend sandbox sender (onboarding@resend.dev) can only email the Resend account owner. "
            "Verify a custom domain in Resend and set RESEND_FROM_EMAIL to email other addresses."
        )
    resp.raise_for_status()
    return "resend"


def _send_via_smtp(to_email, subject, plain_body, html_body):
    smtp_user = (os.environ.get("SMTP_USER") or "").strip()
    smtp_pass = (os.environ.get("SMTP_PASS") or "").strip()
    if not smtp_user or not smtp_pass:
        return None
    smtp_host = (os.environ.get("SMTP_HOST") or "smtp.gmail.com").strip()
    smtp_port = int(os.environ.get("SMTP_PORT") or "587")
    from_email = (os.environ.get("SMTP_FROM") or smtp_user).strip()

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_email
    msg["To"] = to_email
    msg.attach(MIMEText(plain_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if smtp_port == 465:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=12) as server:
            server.login(smtp_user, smtp_pass)
            server.sendmail(from_email, [to_email], msg.as_string())
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=12) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(from_email, [to_email], msg.as_string())
    return "smtp"


def _log_audit(action, target, details):
    try:
        init_db()
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO admin_audit_logs (admin_user_id, action, target, details_json, created_at)
                VALUES (NULL, ?, ?, ?, ?)
                """,
                (action, str(target or "")[:120], json.dumps(details or {}), now),
            )
            conn.commit()
    except Exception:
        pass


class NotificationService:
    """Backend-only notification dispatcher (never referenced by frontend code)."""

    @staticmethod
    def get_admin_recipient():
        return (os.environ.get("ADMIN_PAYMENT_NOTIFY_EMAIL") or _DEFAULT_ADMIN_NOTIFY_EMAIL).strip()

    @staticmethod
    def send_admin_payment_email(payment_details):
        """
        Send verified subscription payment details strictly from the backend.
        Returns internal status dict (must NEVER be returned in public API responses).
        """
        recipient = NotificationService.get_admin_recipient()
        order_id = str(payment_details.get("order_id") or "")
        subject, plain_body, html_body = _build_payment_email(payment_details)

        try:
            # Prefer HTTPS Resend API (works reliably in serverless environments), fallback to SMTP
            provider = _send_via_resend(recipient, subject, plain_body, html_body, sender_name="Rolecraft Billing")
            if not provider:
                provider = _send_via_smtp(recipient, subject, plain_body, html_body)
            if not provider:
                _log_audit(
                    "payment_email_not_configured",
                    order_id,
                    {"note": "Set RESEND_API_KEY or SMTP_USER/SMTP_PASS on the server to enable delivery."},
                )
                return {"sent": False, "provider": None, "reason": "not_configured"}

            _log_audit("payment_email_sent", order_id, {"provider": provider})
            return {"sent": True, "provider": provider}
        except Exception as exc:
            _log_audit(
                "payment_email_failed",
                order_id,
                {"error_type": type(exc).__name__},
            )
            return {"sent": False, "provider": None, "reason": type(exc).__name__}

    @staticmethod
    def send_verification_email(to_email, full_name, code):
        """Send a 6-digit account verification code via Resend (or SMTP fallback)."""
        display_name = html.escape(str(full_name or "").strip() or "there")
        safe_code = html.escape(str(code))
        subject = f"Verify your Rolecraft account — Code: {code}"
        plain_body = (
            f"Hi {full_name or 'there'},\n\n"
            f"Your Rolecraft email verification code is: {code}\n\n"
            "This code expires in 15 minutes. If you did not create a Rolecraft account, you can ignore this email.\n"
        )
        html_body = (
            '<div style="font-family:Arial,sans-serif;color:#111;max-width:520px;">'
            '<h2 style="margin:0 0 12px;padding:12px 14px;background:#FFD23F;border:3px solid #000;">'
            'Verify your Rolecraft account</h2>'
            f'<p style="margin:0 0 12px;">Hi {display_name},</p>'
            '<p style="margin:0 0 12px;">Enter this 6-digit code in your Account page to verify your email:</p>'
            f'<div style="font-family:monospace;font-size:28px;font-weight:800;letter-spacing:6px;'
            f'padding:14px 18px;background:#F5F0E8;border:3px solid #000;display:inline-block;">{safe_code}</div>'
            '<p style="margin:14px 0 0;font-size:12px;color:#555;">'
            'This code expires in 15 minutes. If you did not request this, you can safely ignore this email.</p>'
            '</div>'
        )
        try:
            resend_err = None
            provider = None
            try:
                provider = _send_via_resend(to_email, subject, plain_body, html_body, sender_name="Rolecraft")
            except RuntimeError as exc:
                resend_err = str(exc)
            if not provider:
                provider = _send_via_smtp(to_email, subject, plain_body, html_body)
            if not provider:
                return {
                    "sent": False,
                    "provider": None,
                    "reason": resend_err or "Email delivery is not configured (set RESEND_API_KEY or SMTP_USER/SMTP_PASS in Vercel and redeploy).",
                }
            return {"sent": True, "provider": provider}
        except RuntimeError as exc:
            return {"sent": False, "provider": None, "reason": str(exc)}
        except Exception as exc:
            return {"sent": False, "provider": None, "reason": f"Email send failed ({type(exc).__name__})."}
