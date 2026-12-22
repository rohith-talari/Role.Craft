# RoleCraft AI 2.0 — API Reference

All endpoints accept and return JSON unless stated otherwise. Ownership is enforced strictly against the authenticated session user (`user_id`). Rate-limited AI endpoints return `HTTP 429` with `Retry-After`. Metered plan endpoints return `HTTP 402` with `upgrade_required: true` when quota is exhausted.

## AI Studio & Intelligence Endpoints

### `GET /api/ai/status`
Returns safe, key-free status of the active AI provider (`configured`, `provider`, `model`, `embeddings_available`).

### `GET /api/ai/usage`
Requires authentication (`401` if signed out). Returns metadata-only token/call totals and recent calls for the current user.

### `POST /api/ai/analyze-job`
Analyzes and persists a Job Description into `job_descriptions` and `job_analyses`.
- **Body**: `{ "job_description": "...", "company": "...", "target_role": "...", "career_stage": "fresher", "use_ai": true }`
- **Response**: `analysis_id`, `jd_id`, `parsed_jd`, `skill_tiers` (`mandatory`, `preferred`, `bonus`), `skill_match`, `semantic_ats`, `truncated`, `mode`, `ai_status`.
- **Errors**: `400` on empty/too-short JD, `402` on quota exhausted, `429` on rate limit.

### `POST /api/ai/optimize-resume`
Runs full JD-aware optimization + `ResumeFactValidator` without mutating the Master Profile.
- **Body**: `{ "job_description": "...", "company": "...", "target_role": "...", "career_stage": "fresher", "use_ai": true }`
- **Response**: `jd_id`, `optimized_profile`, `optimization_notes`, `optimization_mode`, `guardrail_blocks`, `fact_validation`, `skill_match`, `ats_before`, `ats_after`, `semantic_before`, `semantic_after`.

### `POST /api/ai/rewrite-summary`
- **Body**: `{ "job_description": "...", "target_role": "...", "resume_version_id": null, "jd_id": null }`
- **Response**: `{ "before": "...", "after": "...", "matched_skills_used": [...], "mode": "...", "blocked_issues": [...] }`

### `POST /api/ai/rewrite-experience`
- **Body**: `{ "job_description": "...", "resume_version_id": null, "jd_id": null }`
- **Response**: `{ "before": [...], "after": [...], "mode": "...", "blocked_issues": [...] }`

### `POST /api/ai/optimize-projects`
- **Body**: `{ "job_description": "...", "target_role": "...", "resume_version_id": null, "jd_id": null }`
- **Response**: `{ "before": [...], "after": [...], "mode": "...", "blocked_issues": [...] }`

### `POST /api/ai/optimize-skills`
Reorders and categorizes verified candidate skills (`programming_languages`, `frameworks_libraries`, `databases_and_tools`, `soft_and_other`). Never inserts missing JD skills.
- **Body**: `{ "job_description": "..." }`

### `POST /api/ai/ats-analysis`
Runs `SemanticMatchingService.analyze()` with configurable weights (normalized to 100%) and career-stage rubric (`student`, `fresher`, `intern`, `experienced`), persisting to `ats_analyses`.
- **Body**: `{ "job_description": "...", "career_stage": "student", "resume_version_id": null, "weights": { "technical_skills": 35, "experience": 25, "responsibilities": 15, "education_certifications": 10, "projects": 10, "role_keywords": 5 } }`
- **Response**: `analysis_id`, `overall_score`, `label`, `career_stage`, `similarity_mode`, `semantic_similarity`, `weights`, `breakdown`, `skill_tiers`, `matched_skills`, `missing_mandatory`, `missing_preferred`, `evidence`, `recommendations`, `disclaimer`.

### `POST /api/ai/generate-version`
Creates and saves an independent targeted resume version without overwriting the Master Profile.
- **Body**: `{ "job_description": "...", "target_role": "...", "company": "...", "version_name": "...", "template_key": "executive", "content": { ... } }`
- **Response (`201`)**: `version`, `fact_validation`, `optimization_notes`, `semantic_ats`.

### `POST /api/ai/career-coach`
Contextual Q&A grounded in the user's saved profile and optional active JD.
- **Body**: `{ "question": "...", "job_description": "...", "target_role": "..." }`
- **Response**: `{ "reply": "...", "action_steps": [...], "mode": "...", "model": "..." }`.

## Resume Versions REST Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/resume-versions` | List current user's versions (also aliased at `/api/versions`). |
| `POST` | `/api/resume-versions` | Save a new version (checks `saved_resumes` entitlement). |
| `GET` | `/api/resume-versions/<id>` | Retrieve a single version owned by current user (`404` otherwise). |
| `PUT` | `/api/resume-versions/<id>` | Update version name/content (strictly owner-scoped). |
| `DELETE` | `/api/resume-versions/<id>` | Delete version (strictly owner-scoped). |

## Existing Core Endpoints (Preserved)

- `GET/POST /` (Builder & Full Preview)
- `POST /generate_pdf` (ReportLab A4 PDF export)
- `POST /generate_docx` (ATS single-column DOCX export)
- `GET/POST /api/profile` (Master Profile CRUD)
- `GET /resume-audit`, `POST /api/audit/analyze`, `POST /api/audit/optimize`, `GET/DELETE /api/audit/reports/<id>`, `GET /api/audit/reports/<id>/file`
- `GET /career-hub`, `/api/truth-check`, `/api/project-enhance`, `/api/recruiter-simulate`, `/api/linkedin-optimize`, `/api/github-analyze`, `/api/career-gap`, `/api/interview/questions`, `/api/interview/evaluate`, `/api/applications`
- `GET /pricing`, `GET /account`, `GET /admin`, `/api/auth/*`, `/api/payments/*`, `/api/webhooks/razorpay`
