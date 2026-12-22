# RoleCraft AI 2.0 — Architecture

## Overview

RoleCraft AI 2.0 is an incremental upgrade of the existing **Flask 3 + Vanilla JS + Neon PostgreSQL** application (`https://rolecraft-sooty.vercel.app/`). All existing features, routes, templates, dark/light themes, typography controls, and neubrutalist design tokens are preserved intact.

## System Layers

```text
Browser (Vanilla JS, Jinja2 Templates, static/neubrutalism.css)
  ├── /              → Builder (templates/resume_form.html, static/builder.js)
  ├── /ai-studio     → AI Resume Studio (templates/ai_studio.html, static/ai_studio.js)
  ├── /resume-audit  → Resume Audit & ATS Intelligence (templates/resume_audit.html)
  ├── /career-hub    → Career Intelligence Hub (templates/career_hub.html)
  ├── /pricing       → SaaS Plans & Razorpay Checkout (templates/pricing.html)
  └── /account       → Auth, Email Verification, History & Exports (templates/account.html)
          │
          ▼
Flask 3 Backend (app.py, Python 3.12+/3.13, @vercel/python)
  ├── AIProviderService      → Provider-independent OpenAI / Gemini facade + rate limiter
  ├── JDParsingService       → Structured JD extraction + mandatory/preferred/bonus tiers
  ├── SemanticMatchingService→ Hybrid lexical-cosine / dense-embedding ATS scoring (35/25/15/10/10/5)
  ├── ResumeOptimizationService & ResumeRewriterService → Section & full-resume rewriting
  ├── ResumeFactValidator    → Strict anti-fabrication guardrail (blocks unverified numbers/skills/employers)
  ├── CareerCoachService     → Contextual Q&A grounded strictly in profile + active JD
  ├── ResumeVersionService   → Independent multi-role versions (user_id isolated)
  ├── EntitlementService     → Server-side plan quotas & HTTP 402 upgrade enforcement
  └── ResumeExportService    → ReportLab A4 PDF (Vercel-native) + pure-Python OOXML DOCX
          │
          ▼
Data Layer (db.py)
  ├── Neon PostgreSQL (psycopg v3, prepare_threshold=None for PgBouncer transaction pooler)
  ├── Neon Object Storage (private S3-compatible bucket via pure-Python AWS SigV4)
  └── SQLite fallback for isolated local development/testing
```

## Key Architectural Guarantees

1. **Master Profile Preservation**: `user_profiles` / `master_profile` are never mutated by optimization, rewriting, auditing, or version generation. Targeted versions live independently in `resume_versions`.
2. **Strict Anti-Fabrication**: Every LLM rewrite passes through `ResumeFactValidator`, which compares output against the candidate's verified evidence corpus and blocks invented numbers, unverified technical skills, and unknown employers.
3. **Career-Stage Fairness**: `SemanticMatchingService` supports `student`, `fresher`, `intern`, and `experienced` rubrics so entry-level candidates are not unfairly penalized for lacking full-time employment history.
4. **Prompt-Injection Defense**: Pasted job descriptions and user questions are fenced as untrusted data (`_wrap_untrusted`), stripped of control chars, and bounded by length limits.
5. **Privacy-Safe AI Usage Tracking**: `ai_usage` stores metadata only (`provider`, `model`, `endpoint`, `prompt_tokens`, `completion_tokens`, `status`, `latency_ms`, `created_at`). Prompts, resumes, and JDs are never logged.
6. **Transparent Engine Fallback**: When `OPENAI_API_KEY` or `GEMINI_API_KEY` is absent or unavailable, RoleCraft returns honest `mode: "deterministic"` results rather than fabricating LLM output.
7. **Zero-Leak Secret Management**: All AI, database, email, storage, and Razorpay credentials stay server-side in environment variables.

## Database Tables (RoleCraft AI 2.0 Additions)

| Table | Purpose |
|---|---|
| `job_analyses` | Saved structured JD analyses (`mandatory`/`preferred`/`bonus` tiers, role, company, mode). |
| `ats_analyses` | Saved hybrid semantic ATS reports with configurable weights and career stage. |
| `resume_optimizations` | Section-level before/after audit log and count of blocked unverified additions. |
| `ai_usage` | Metadata-only provider/token/latency log (no PII, resume text, or JD text). |

All four tables are created idempotently (`CREATE TABLE IF NOT EXISTS`) on both PostgreSQL and SQLite without touching existing tables or records.
