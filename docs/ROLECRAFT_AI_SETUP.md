# RoleCraft AI 2.0 — Setup & Deployment Guide

## Environment Variables

Configure these in `.env.local` for local runs (gitignored) and in **Vercel → Project Settings → Environment Variables** for production. Never commit `.env` or API keys to Git.

### AI Provider Configuration (Server-Side Only)

| Variable | Required | Description |
|---|---|---|
| `GEMINI_API_KEY` | **Primary (Vercel)** | Enables live Google Gemini structured JSON rewriting and dense embeddings. Also detects `GOOGLE_API_KEY`, `GOOGLE_GEMINI_API_KEY`, and `GEMINI_KEY` automatically. |
| `GEMINI_MODEL` | Optional | Defaults to `gemini-2.5-flash` (with automatic `gemini-2.0-flash` fallback on HTTP 404). |
| `GEMINI_EMBED_MODEL` | Optional | Defaults to `gemini-embedding-001`. |
| `AI_PROVIDER` | Optional | `gemini` or `openai`. Defaults to **Gemini-first** auto-detection when a Gemini key is set. |
| `OPENAI_API_KEY` | Optional | Optional alternative provider for structured JSON rewriting and embeddings. |
| `OPENAI_MODEL` | Optional | Defaults to `gpt-4o-mini`. Verify model availability for your key. |
| `OPENAI_EMBED_MODEL` | Optional | Defaults to `text-embedding-3-small`. |
| `AI_RATE_LIMIT_PER_MIN` | Optional | Per-user/IP sliding-window limit per AI endpoint (default: `30`). |

> If neither `GEMINI_API_KEY` nor `OPENAI_API_KEY` is set, RoleCraft runs cleanly in `deterministic` mode using local rule extraction, lexical-cosine similarity, and `ResumeFactValidator`.

### Core Infrastructure Variables

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Strong random Flask session signing key (required in production). |
| `DATABASE_URL` | Neon PostgreSQL pooled connection URL (`psycopg` v3, `prepare_threshold=None`). |
| `DATABASE_URL_UNPOOLED` | Direct Neon PostgreSQL URL for maintenance/migrations. |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_ENDPOINT_URL_S3`, `AWS_REGION` | Neon Object Storage credentials for private audit file storage. |
| `RESEND_API_KEY` | Email OTP verification & notifications (or `RESEND_VERIFICATION_KEY`). |
| `RESEND_FROM_EMAIL` | Verified custom sender domain (note: `onboarding@resend.dev` only delivers to the Resend account owner). |
| `SMTP_USER`, `SMTP_PASS`, `SMTP_HOST`, `SMTP_PORT` | Optional SMTP fallback (used automatically if Resend sandbox rejects an external recipient with HTTP 403). |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | Razorpay checkout, verification, and webhook signature validation. |
| `ADMIN_NOTIFICATION_EMAIL` | Backend-only payment alert recipient (never exposed to frontend). |

## Local Development

```powershell
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000/ai-studio` (or `/` for the Resume Builder).

## Vercel Deployment Notes

- Deployment uses `@vercel/python` via `vercel.json` routing directly to `app.py`.
- Keep `neon.ts`, `package.json`, and `package-lock.json` untracked so Vercel continues detecting the app as a Python Flask deployment rather than a Node build.
- PDF export uses pure-Python **ReportLab** (`services/pdf_fallback_service.py`) so A4 PDF downloads work natively on Vercel without `wkhtmltopdf`.
- Database schema migrations run automatically and idempotently (`CREATE TABLE IF NOT EXISTS`) via `db.init_db()`.
