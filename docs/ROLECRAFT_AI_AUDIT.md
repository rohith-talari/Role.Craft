# RoleCraft AI — Existing Project Audit

**Audit Date:** 2026-12-22  
**Live Deployment:** https://rolecraft-sooty.vercel.app/  
**Repository:** `rohith-talari/Role.Craft` (`main`)

## 1. Existing Architecture
- **Backend:** Python 3.13 + **Flask 3** (`app.py`, 49 routes) with modular `services/` layer (29 Python modules).
- **Frontend:** Server-rendered **Jinja2** templates (`templates/*.html`, 7 PDF templates in `templates/pdf/*.html`), **vanilla CSS3** (`static/neubrutalism.css`), and **vanilla JS** (`app.js`, `builder.js`, `audit.js`, `career_hub.js`). No SPA build step.
- **Database:** **Neon Lakebase PostgreSQL** via **`psycopg[binary]` v3** (`prepare_threshold=None` for PgBouncer compatibility; `pg8000` fallback), plus local SQLite fallback (`db.py`). 14 existing tables including `users`, `user_profiles`, `master_profile`, `job_descriptions`, `resume_versions`, `audit_reports`, `subscription_plans`, `user_subscriptions`, `payment_transactions`, `payment_webhook_events`, `usage_records`, `applications`, `interview_sessions`, `admin_audit_logs`.
- **Object Storage:** **Neon Object Storage** private S3-compatible bucket (`uploads`) accessed via custom pure-Python AWS SigV4 client (`services/object_storage_service.py`).
- **Auth & Billing:** Werkzeug password hashing, 30-day `HttpOnly`/`SameSite=Lax` sessions, Resend/SMTP 6-digit OTP email verification, Razorpay Orders + Checkout + HMAC webhooks, 4 plans (`free`, `daily_pass` ₹50/day, `pro` ₹199/mo, `career_elite` ₹399/mo), HTTP `402` upgrade enforcement.
- **Deployment:** Vercel `@vercel/python` runtime (`vercel.json`) with `includeFiles` bundling `app.py`, `db.py`, `services/**`, `templates/**`, `static/**`.

## 2. Existing Functionality Status
| Feature | Current State | Notes |
| --- | --- | --- |
| Resume Builder & Live A4 Preview | Functional | 7 templates, 6 accent colors, 10 ATS fonts + size/spacing/bold/case toggles, draft auto-save |
| Master Profile | Functional | Account-scoped (`user_profiles`) + guest fallback (`master_profile`); never overwritten by version creation |
| Job Description Matching | Heuristic + optional LLM | `jd_parsing_service.py` + `skill_matching_service.py`; needs Mandatory/Preferred/Bonus tiers & persistent `job_analyses` |
| Resume Optimization | Heuristic + optional LLM | `resume_optimization_service.py`; lacks dedicated section-level rewrite endpoints & fact validator report |
| ATS Resume Audit | Functional (heuristic) | `resume_audit_service.py` + `ats_validation_service.py`; needs career-stage-aware scoring & semantic evidence |
| Resume Version Management | Functional | `/api/versions` CRUD scoped by `user_id`; needs REST aliases `/api/resume-versions` & side-by-side comparison |
| PDF Export | Functional (dual engine) | Local `wkhtmltopdf` + serverless pure-Python **ReportLab** fallback covering all 7 templates & fonts |
| DOCX Export | Functional | Pure-Python OOXML `.docx` generator + `python-docx` path honoring font/size/bold/case |
| Career Hub | Functional (heuristic) | Truth check, project enhancer, recruiter 3-lens, LinkedIn, GitHub API, career gap, 12-role interview simulator, tracker |
| AI Provider Layer | Partial | `services/ai_client.py` supports Gemini/OpenAI JSON calls, but lacks explicit `AI_PROVIDER`, embeddings, token tracking, `ai_usage` DB table, and rate limiting |
| AI Career Coach | Missing | Needs contextual chat endpoint grounded in user's master profile + selected JD |
| AI Resume Studio UI | Missing | Dedicated `/ai-studio` workspace matching existing design system |

## 3. Environment Variables Detected (Names Only)
- Present in `.env.local`: `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `NEON_BRANCH`, `NEON_BRANCH_ID`, `NEON_FUNCTION_HOST_SUFFIX`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_ENDPOINT_URL_S3`, `AWS_REGION`, `RESEND_API_KEY`.
- **Not configured yet:** `AI_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL`. Live LLM calls remain cleanly gated until credentials are supplied.

## 4. Risks & Upgrade Strategy
- **Zero regressions:** Keep all 49 existing routes, templates, Neon Postgres schema, Object Storage, Razorpay, Resend, and PDF/DOCX exports untouched.
- **Database safety:** Add only new tables (`job_analyses`, `ats_analyses`, `resume_optimizations`, `ai_usage`) via idempotent `CREATE TABLE IF NOT EXISTS`.
- **Factuality & prompt injection:** Wrap all untrusted JD/resume text in explicit XML delimiters and enforce `ResumeFactValidator` on every rewrite before returning to users.
- **Privacy:** Never store raw resume/JD text in `ai_usage` logs; record only metadata (user ID, provider, model, endpoint, token counts, latency, status).
- **Bundle size:** Zero heavy ML/SDK packages added (`requests` already installed calls OpenAI/Gemini REST APIs directly, keeping Vercel well below 250 MB).
