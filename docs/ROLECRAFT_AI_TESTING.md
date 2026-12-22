# RoleCraft AI 2.0 — Testing & Verification Guide

## Automated Suite

Run syntax checks and the isolated backend/AI/security verification suite:

```powershell
python -m compileall -q app.py db.py services
node --check static/ai_studio.js
python scratch/test_rolecraft_ai_upgrade.py
```

## Coverage Matrix

| Area | Verification |
|---|---|
| AI Provider Fallback | Missing API key returns `mode: "deterministic"`, `used_ai: False` without crashing. |
| Structured LLM Parsing (Mocked) | OpenAI & Gemini JSON responses (including fenced JSON) parse correctly and track token usage. |
| Error Handling | HTTP 401 bails out immediately (no retry storm), HTTP 500 retries with backoff, malformed JSON returns graceful fallback. |
| Privacy-Safe Logging | `ai_usage` table logs metadata only (`provider`, `model`, `endpoint`, token counts, latency) with zero resume/JD/PII text. |
| Fact Validator | Blocks fabricated numbers/percentages, unverified technical skills, and invented employers; accepts verified facts. |
| Semantic ATS Engine | Normalizes custom weights to 100%, applies career-stage rubrics (`student`/`fresher`/`intern`/`experienced`), emits `mandatory`/`preferred`/`bonus` tiers and evidence snippets. |
| Full Optimization & Rewriters | `/api/ai/optimize-resume`, `/api/ai/rewrite-summary`, `/api/ai/rewrite-experience`, `/api/ai/optimize-projects`, `/api/ai/optimize-skills` run without adding missing skills or mutating Master Profile. |
| Version CRUD & Isolation | `/api/resume-versions` supports GET/POST/PUT/DELETE with strict cross-user `404` isolation; Master Profile remains untouched. |
| Rate Limiting | Sliding-window limiter returns `HTTP 429` with `Retry-After`. |
| Exports & Regression | ReportLab `/generate_pdf` emits `%PDF` bytes, `/generate_docx` emits `PK` OOXML bytes, and all existing HTML routes return `200`. |

## Live Credential Status

- **Neon PostgreSQL**: Verified directly via `db.init_db()` ensuring `job_analyses`, `ats_analyses`, `resume_optimizations`, and `ai_usage` exist on the live database without altering existing records.
- **OpenAI / Gemini Live LLM Calls**: **Blocked locally** because neither `OPENAI_API_KEY` nor `GEMINI_API_KEY` is present in `.env.local`. Live provider integration tests must be run once credentials are added to server environment variables.

## Manual End-to-End Acceptance Checklist

1. Sign in at `/account` and save your Master Profile in `/` (Builder).
2. Navigate to **AI Studio** (`/ai-studio`).
3. Paste a target Job Description, choose a career stage, and click **Analyze Job Description**.
4. Confirm Mandatory, Preferred, Bonus, Matched, and Missing skill chips render accurately.
5. Click **Optimize Resume** (or individual section rewriters) and inspect the **Fact Check** badge.
6. Adjust ATS weights in panel 04 and click **Run ATS Analysis** to confirm scores re-normalize and evidence snippets display.
7. Click **Generate & Save Version**, then **Compare vs Master** in panel 05.
8. Open the version in Builder and export A4 PDF & DOCX.
9. Confirm the original Master Profile remains unchanged.
10. Ask a skill-gap or project question in **AI Career Coach**.
