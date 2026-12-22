import json
import os
import re
from datetime import datetime, timedelta, timezone
from flask import Flask, g, jsonify, make_response, redirect, render_template, request, session

from db import get_connection, get_storage_status, init_db
from skills_extractor import analyze_resume, parse_skills_list
from job_fetcher import fetch_jobs_simple, match_jobs_to_user
from job_finder import find_jobs

from services.ai_client import get_ai_status
from services.ai_provider_service import AIProviderService
from services.candidate_profile_service import CandidateProfileService
from services.job_description_service import JDValidationError, JobDescriptionService
from services.jd_parsing_service import JDParsingService
from services.skill_matching_service import SkillMatchingService
from services.skill_gap_analysis_service import SkillGapAnalysisService
from services.resume_optimization_service import ResumeOptimizationService
from services.ats_scoring_service import ATSScoringService
from services.resume_version_service import ResumeVersionService
from services.resume_export_service import ResumeExportService, safe_filename
from services.resume_parser_service import ResumeParserService, ResumeParseError
from services.resume_audit_service import ResumeAuditService
from services.audit_report_service import AuditReportService
from services.auth_service import AuthService, AuthError
from services.entitlement_service import EntitlementService, is_payments_enabled
from services.payment_service import PaymentService, PaymentError
from services.admin_analytics_service import AdminAnalyticsService
from services.object_storage_service import ObjectStorageService
from services.resume_truth_service import ResumeTruthService
from services.project_enhancement_service import ProjectEnhancementService
from services.resume_fact_validator import ResumeFactValidator
from services.semantic_matching_service import (
    DEFAULT_WEIGHTS,
    VALID_STAGES,
    SemanticMatchingService,
)
from services.resume_rewriter_service import ResumeRewriterService
from services.career_coach_service import CareerCoachService
from services.career_intelligence_service import (
    RecruiterPerspectiveService,
    LinkedInOptimizerService,
    GitHubAnalyzerService,
    CareerGapService,
    InterviewSimulatorService,
)
from services.application_tracker_service import ApplicationTrackerService, VALID_STATUSES

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "static"),
)
app.secret_key = os.environ.get("SECRET_KEY", "rolecraft-dev-secret-change-in-production")
app.permanent_session_lifetime = timedelta(days=30)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 600


def _current_user():
    if hasattr(g, "_cached_user"):
        return g._cached_user
    uid = session.get("user_id")
    user = AuthService.get_by_id(uid) if uid else None
    g._cached_user = user
    return user


def _current_user_id():
    user = _current_user()
    return user["id"] if user else None


@app.context_processor
def inject_user_context():
    return {"current_user": _current_user(), "payments_enabled": is_payments_enabled()}

# Initialize SQLite tables on startup (idempotent, non-destructive)
init_db()

# Allowed accent colors from neubrutalism.com palette
ACCENT_OPTIONS = {
    "yellow": {"label": "Brutal Yellow", "hex": "#FFD23F", "soft": "#FFF3C4"},
    "pink": {"label": "Hot Coral", "hex": "#FF6B6B", "soft": "#FFE0E0"},
    "blue": {"label": "Electric Blue", "hex": "#74B9FF", "soft": "#E3F2FD"},
    "green": {"label": "Acid Mint", "hex": "#88D498", "soft": "#E8F5E9"},
    "purple": {"label": "Soft Violet", "hex": "#B8A9FA", "soft": "#F0ECFF"},
    "orange": {"label": "Tangerine", "hex": "#FFA552", "soft": "#FFF0E0"},
}

TEMPLATE_OPTIONS = {
    "neubrutalist": "pdf/neubrutalist.html",
    "executive": "pdf/executive.html",
    "minimal": "pdf/minimal.html",
    "compact": "pdf/compact.html",
    "technical": "pdf/technical.html",
    "academic": "pdf/academic.html",
    "modern": "pdf/modern.html",
}

FONT_OPTIONS = {
    "default": {"label": "Template Default", "badge": "Auto", "css": "", "docx": "Calibri"},
    "times": {"label": "Times New Roman", "badge": "Classic Serif • ATS", "css": "'Times New Roman', Times, Georgia, serif", "docx": "Times New Roman"},
    "arial": {"label": "Arial", "badge": "Classic Sans • ATS", "css": "Arial, Helvetica, sans-serif", "docx": "Arial"},
    "calibri": {"label": "Calibri", "badge": "Corporate Sans • ATS", "css": "Calibri, Carlito, Arial, sans-serif", "docx": "Calibri"},
    "georgia": {"label": "Georgia", "badge": "Modern Serif • ATS", "css": "Georgia, 'Times New Roman', serif", "docx": "Georgia"},
    "garamond": {"label": "Garamond", "badge": "Refined Serif • ATS", "css": "'EB Garamond', Garamond, Georgia, serif", "docx": "Garamond"},
    "helvetica": {"label": "Helvetica", "badge": "Swiss Sans • ATS", "css": "'Helvetica Neue', Helvetica, Arial, sans-serif", "docx": "Helvetica"},
    "verdana": {"label": "Verdana", "badge": "Wide Sans • ATS", "css": "Verdana, Geneva, Arial, sans-serif", "docx": "Verdana"},
    "inter": {"label": "Inter", "badge": "Clean Sans • ATS", "css": "'Inter', Arial, sans-serif", "docx": "Calibri"},
    "lato": {"label": "Lato", "badge": "Modern Sans • ATS", "css": "'Lato', Arial, sans-serif", "docx": "Lato"},
}


def _to_bool(val, default=True):
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() not in ("0", "false", "no", "off")


def _resolve_typography(form_dict):
    fk = str(form_dict.get("font_family") or "default").strip().lower()
    if fk not in FONT_OPTIONS:
        fk = "default"
    try:
        fs = float(form_dict.get("font_size") or 10.5)
    except (TypeError, ValueError):
        fs = 10.5
    fs = max(8.5, min(14.0, round(fs * 2) / 2))
    try:
        lh = float(form_dict.get("line_height") or 1.42)
    except (TypeError, ValueError):
        lh = 1.42
    lh = max(1.15, min(1.85, round(lh, 2)))
    bold_headings = _to_bool(form_dict.get("bold_headings"), default=True)
    bold_roles = _to_bool(form_dict.get("bold_roles"), default=True)
    bold_body = _to_bool(form_dict.get("bold_body"), default=False)
    uppercase_headings = _to_bool(form_dict.get("uppercase_headings"), default=True)
    opt = FONT_OPTIONS[fk]
    return {
        "font_family": fk,
        "font_label": opt["label"],
        "font_css": opt["css"],
        "docx_font": opt["docx"],
        "font_size": fs,
        "line_height": lh,
        "bold_headings": bold_headings,
        "bold_roles": bold_roles,
        "bold_body": bold_body,
        "uppercase_headings": uppercase_headings,
    }


def _build_pdf_typography_css(typo):
    rules = []
    font_css = typo.get("font_css")
    if font_css:
        rules.append(f"body, .page, .main, .side, .name, .role, .sec-title, .item-head, .item-sub, .bullets, p, div, span, li {{ font-family: {font_css} !important; }}")
    fs = typo.get("font_size", 10.5)
    lh = typo.get("line_height", 1.42)
    rules.append(f"body {{ font-size: {fs}pt !important; line-height: {lh} !important; font-weight: {600 if typo.get('bold_body') else 400} !important; }}")
    rules.append(f".bullets, .bullets li, .summary, p {{ font-size: {max(8.0, round(fs - 0.5, 1))}pt !important; line-height: {lh} !important; font-weight: {600 if typo.get('bold_body') else 400} !important; }}")
    hw = 700 if typo.get("bold_headings") else 400
    ht = "uppercase" if typo.get("uppercase_headings") else "none"
    rules.append(f".name, .sec-title, .side-title, h1, h2 {{ font-weight: {hw} !important; }}")
    rules.append(f".sec-title, .side-title, h2 {{ text-transform: {ht} !important; }}")
    rw = 700 if typo.get("bold_roles") else 400
    rules.append(f".item-head, .item-head span:first-child, .role {{ font-weight: {rw} !important; }}")
    return "<style id=\"rc-typography-override\">\n" + "\n".join(rules) + "\n</style>"


def _split_bullets(text):
    if not text:
        return []
    return [re.sub(r"^\s*[-•*]\s*", "", ln).strip() for ln in str(text).splitlines() if ln.strip()]


def _parse_json_items(raw_json, keys):
    if not raw_json:
        return []
    try:
        parsed = raw_json if isinstance(raw_json, list) else json.loads(raw_json)
        if not isinstance(parsed, list):
            return []
    except (TypeError, ValueError):
        return []

    cleaned = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        row = {k: str(item.get(k, "")).strip() for k in keys}
        if any(row.values()):
            if "highlights" in row:
                row["bullets"] = _split_bullets(row["highlights"])
            cleaned.append(row)
    return cleaned


def _build_resume_context(form_dict):
    """Normalize form/JSON payload into a unified template & export context."""
    template_key = form_dict.get("template", "neubrutalist")
    if template_key not in TEMPLATE_OPTIONS:
        template_key = "neubrutalist"

    accent_key = form_dict.get("accent", "yellow")
    if accent_key not in ACCENT_OPTIONS:
        accent_key = "yellow"
    accent = ACCENT_OPTIONS[accent_key]

    experience_items = _parse_json_items(
        form_dict.get("experience") if isinstance(form_dict.get("experience"), list) else form_dict.get("experience_json"),
        ["role", "company", "location", "dates", "highlights"],
    )
    if not experience_items and isinstance(form_dict.get("experience"), str) and form_dict.get("experience").strip():
        experience_items.append({
            "role": "",
            "company": "",
            "location": "",
            "dates": "",
            "highlights": form_dict["experience"].strip(),
            "bullets": _split_bullets(form_dict["experience"]),
        })

    education_items = _parse_json_items(
        form_dict.get("education") if isinstance(form_dict.get("education"), list) else form_dict.get("education_json"),
        ["degree", "school", "dates", "details"],
    )
    if not education_items and isinstance(form_dict.get("education"), str) and form_dict.get("education").strip():
        education_items.append({
            "degree": form_dict["education"].strip(),
            "school": "",
            "dates": "",
            "details": "",
        })

    project_items = _parse_json_items(
        form_dict.get("projects") if isinstance(form_dict.get("projects"), list) else form_dict.get("projects_json"),
        ["name", "tech", "link", "highlights"],
    )
    if not project_items and isinstance(form_dict.get("projects"), str) and form_dict.get("projects").strip():
        project_items.append({
            "name": "Projects",
            "tech": "",
            "link": "",
            "highlights": form_dict["projects"].strip(),
            "bullets": _split_bullets(form_dict["projects"]),
        })

    skills_list = parse_skills_list(form_dict.get("skills", ""))
    certifications = _split_bullets(form_dict.get("certifications", ""))
    languages = parse_skills_list(form_dict.get("languages", ""))

    analysis = analyze_resume(
        form_dict,
        experience_items=experience_items,
        education_items=education_items,
        project_items=project_items,
        job_description=form_dict.get("job_description", ""),
    )

    return {
        "data": form_dict,
        "name": str(form_dict.get("name") or "").strip(),
        "title": str(form_dict.get("title") or "").strip(),
        "email": str(form_dict.get("email") or "").strip(),
        "phone": str(form_dict.get("phone") or "").strip(),
        "location": str(form_dict.get("location") or "").strip(),
        "linkedin": str(form_dict.get("linkedin") or "").strip(),
        "portfolio": str(form_dict.get("portfolio") or "").strip(),
        "summary": str(form_dict.get("summary") or "").strip(),
        "experience_items": experience_items,
        "education_items": education_items,
        "project_items": project_items,
        "skills_list": skills_list,
        "skills": ", ".join(skills_list),
        "certifications": certifications,
        "languages": languages,
        "template_key": template_key,
        "accent_key": accent_key,
        "accent_hex": accent["hex"],
        "accent_soft": accent["soft"],
        "typography": _resolve_typography(form_dict),
        "analysis": analysis,
    }


def _resolve_profile(payload):
    """Use supplied profile payload, falling back to saved master profile for current account."""
    if payload and any(
        payload.get(k) for k in ("name", "skills", "summary", "experience", "experience_json", "projects", "projects_json")
    ):
        return CandidateProfileService.normalize_profile(payload)
    saved = CandidateProfileService.get_master_profile(user_id=_current_user_id())
    return saved["profile"] if saved else CandidateProfileService.normalize_profile({})


# ============================================================
# EXISTING HTML ROUTES (UI preserved!)
# ============================================================

@app.route("/favicon.png", methods=["GET"])
@app.route("/favicon.ico", methods=["GET"])
def favicon():
    return app.send_static_file("favicon.png")


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        form_dict = request.form.to_dict()
        ctx = _build_resume_context(form_dict)
        return render_template(
            "resume_preview.html",
            accent_options=ACCENT_OPTIONS,
            font_options=FONT_OPTIONS,
            **ctx,
        )

    return render_template(
        "resume_form.html",
        accent_options=ACCENT_OPTIONS,
        font_options=FONT_OPTIONS,
        ai_status=get_ai_status(),
    )


@app.route("/generate_pdf", methods=["POST"])
def generate_pdf():
    """Render selected template to selectable A4 PDF via wkhtmltopdf."""
    form_dict = request.form.to_dict()
    ctx = _build_resume_context(form_dict)
    rendered = render_template(TEMPLATE_OPTIONS[ctx["template_key"]], **ctx)
    typo_css = _build_pdf_typography_css(ctx["typography"])
    if "</head>" in rendered:
        rendered = rendered.replace("</head>", typo_css + "\n</head>", 1)
    else:
        rendered = typo_css + "\n" + rendered

    try:
        pdf_bytes = ResumeExportService.render_pdf(rendered, template_key=ctx["template_key"], ctx=ctx)
    except Exception as exc:
        return (
            render_template(
                "resume_preview.html",
                accent_options=ACCENT_OPTIONS,
                font_options=FONT_OPTIONS,
                pdf_error=f"PDF export unavailable ({exc}). Use 'Print / Save PDF' or 'Download DOCX' instead.",
                **ctx,
            ),
            200,
        )

    response = make_response(pdf_bytes)
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f'attachment; filename="{safe_filename(ctx["name"], "pdf")}"'
    return response


@app.route("/generate_docx", methods=["POST"])
def generate_docx():
    """Export an ATS-friendly single-column DOCX resume."""
    form_dict = request.form.to_dict()
    ctx = _build_resume_context(form_dict)
    docx_bytes = ResumeExportService.render_docx(ctx)

    response = make_response(docx_bytes)
    response.headers["Content-Type"] = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    response.headers["Content-Disposition"] = f'attachment; filename="{safe_filename(ctx["name"], "docx")}"'
    return response


@app.route("/analyze_and_match", methods=["POST"])
def analyze_and_match():
    """Analyze resume, compute skill profile, and return tailored job search tracks."""
    form_dict = request.form.to_dict()
    ctx = _build_resume_context(form_dict)
    analysis = ctx["analysis"]
    location = ctx["location"] or "India"

    jobs = fetch_jobs_simple(
        analysis["skills"],
        location=location,
        max_results=6,
        title=ctx["title"],
    )
    matched_jobs = match_jobs_to_user(analysis["skills"], jobs)

    return render_template(
        "job_matches.html",
        skills=analysis["skills"],
        categorized_skills=analysis["categorized_skills"],
        experience=analysis["experience_years"],
        score=analysis["score"],
        score_label=analysis["label"],
        role_suggestions=analysis["role_suggestions"],
        tips=analysis["tips"],
        jd_match=analysis["jd_match"],
        jobs=matched_jobs,
        location=location,
        user_data=form_dict,
    )


@app.route("/find_jobs", methods=["POST"])
def find_jobs_route():
    """Direct skill job lookup route (XSS-safe)."""
    form_dict = request.form.to_dict()
    skills = parse_skills_list(form_dict.get("skills", ""))[:4]
    location = (form_dict.get("location") or "India").strip()
    if not skills:
        skills = [form_dict.get("title", "").strip() or "Software Developer"]

    results = {skill: find_jobs(skill, location=location, max_results=5) for skill in skills}
    return render_template(
        "job_results.html",
        skills=", ".join(skills),
        location=location,
        results=results,
    )


# ============================================================
# INTELLIGENCE API ROUTES
# ============================================================

@app.route("/api/ai/status", methods=["GET"])
def api_ai_status():
    """Return safe, key-free status of configured AI provider."""
    return jsonify(get_ai_status())


@app.route("/api/ai/test", methods=["GET", "POST"])
def api_ai_test():
    """Key-free live Gemini / AI provider connectivity probe (rate-limited)."""
    rl = _ai_rate_limit_guard("ai-test")
    if rl:
        return rl
    status = AIProviderService.status()
    if not status["configured"]:
        return jsonify({"ok": False, "status": status, "reason": "no_api_key"}), 200
    data, meta = AIProviderService.complete_json(
        "Return strict JSON only: {\"ok\": true, \"greeting\": \"short hello\"}.",
        "Ping check.",
        validator=lambda d: d.get("ok") is True,
        user_id=_current_user_id(),
        endpoint="/api/ai/test",
        timeout=15,
    )
    return jsonify({
        "ok": bool(data and meta.get("used_ai")),
        "provider": meta.get("provider"),
        "model": meta.get("model"),
        "latency_ms": meta.get("latency_ms"),
        "reason": meta.get("reason", "ok"),
        "configured_provider": status["provider"],
        "configured_model": status["model"],
    })


@app.route("/api/profile", methods=["GET", "POST"])
def api_profile():
    """Single source of truth endpoint for saving/retrieving master candidate profile."""
    uid = _current_user_id()
    if request.method == "GET":
        saved = CandidateProfileService.get_master_profile(user_id=uid)
        if not saved:
            return jsonify({"exists": False, "profile": None})
        return jsonify({"exists": True, "profile": saved["profile"], "updated_at": saved["updated_at"]})

    payload = request.get_json(silent=True) or request.form.to_dict()
    saved = CandidateProfileService.save_master_profile(payload, user_id=uid)
    return jsonify({"saved": True, "profile": saved["profile"], "updated_at": saved["updated_at"]})


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    """Real-time JSON analysis endpoint for live ATS score & JD keyword match."""
    payload = request.get_json(silent=True) or request.form.to_dict()
    ctx = _build_resume_context(payload)
    return jsonify(ctx["analysis"])


def _upgrade_required_response(info):
    return jsonify({
        "error": info.get("reason", "Plan limit reached. Upgrade your plan to continue."),
        "upgrade_required": True,
        "feature": info.get("feature", ""),
        "plan_code": info.get("plan_code", "free"),
        "plan_name": info.get("plan_name", "Free Plan"),
        "used": info.get("used", 0),
        "limit": info.get("limit", 0),
        "upgrade_url": "/pricing",
    }), 402


@app.route("/api/jd/analyze", methods=["POST"])
def api_jd_analyze():
    """Parse & persist a Job Description, returning structured JSON + match & gap analysis."""
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "jd_analyses")
    if not allowed:
        return _upgrade_required_response(info)

    payload = request.get_json(silent=True) or request.form.to_dict()
    raw_jd = payload.get("job_description") or payload.get("jd_text") or ""
    use_ai = bool(payload.get("use_ai", True))
    save_jd = bool(payload.get("save", True))

    try:
        jd_record = JobDescriptionService.analyze_and_save(raw_jd, save=save_jd, use_ai=use_ai)
    except JDValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    EntitlementService.record_usage(uid, "jd_analyses")

    parsed_jd = jd_record["parsed"]
    profile_data = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
    profile = _resolve_profile(profile_data)

    match_report = SkillMatchingService.match(profile, parsed_jd)
    gap_report = SkillGapAnalysisService.analyze(parsed_jd, match_report, use_ai=use_ai)
    ats_report = ATSScoringService.evaluate(
        profile,
        parsed_jd=parsed_jd,
        match_report=match_report,
        template_key=profile.get("template", "executive"),
        use_ai=False,
    )

    return jsonify({
        "jd_id": jd_record["id"],
        "parsed_jd": parsed_jd,
        "truncated": jd_record["truncated"],
        "skill_match": match_report,
        "skill_gap": gap_report,
        "ats_report": ats_report,
        "ai_status": get_ai_status(),
    })


@app.route("/api/optimize", methods=["POST"])
def api_optimize():
    """
    Full JD-aware resume optimization pipeline.
    Never overwrites master_profile. Returns before/after ATS reports and
    strictly validated optimized content.
    """
    payload = request.get_json(silent=True) or request.form.to_dict()
    raw_jd = payload.get("job_description") or payload.get("jd_text") or ""
    use_ai = bool(payload.get("use_ai", True))
    save_version = bool(payload.get("save_version", False))
    version_name = (payload.get("version_name") or "").strip()

    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "resume_generations")
    if not allowed:
        return _upgrade_required_response(info)
    if save_version:
        s_ok, s_info = EntitlementService.check_entitlement(uid, "saved_resumes")
        if not s_ok:
            return _upgrade_required_response(s_info)

    try:
        jd_record = JobDescriptionService.analyze_and_save(raw_jd, save=True, use_ai=use_ai)
    except JDValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    EntitlementService.record_usage(uid, "resume_generations")

    parsed_jd = jd_record["parsed"]
    profile_data = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
    profile = _resolve_profile(profile_data)

    before_match = SkillMatchingService.match(profile, parsed_jd)
    before_ats = ATSScoringService.evaluate(
        profile,
        parsed_jd=parsed_jd,
        match_report=before_match,
        template_key=profile.get("template", "executive"),
    )

    opt_result = ResumeOptimizationService.optimize(profile, parsed_jd, before_match, use_ai=use_ai)
    opt_profile = opt_result["optimized_profile"]

    after_match = SkillMatchingService.match(opt_profile, parsed_jd)
    gap_report = SkillGapAnalysisService.analyze(parsed_jd, after_match, use_ai=use_ai)
    after_ats = ATSScoringService.evaluate(
        opt_profile,
        parsed_jd=parsed_jd,
        match_report=after_match,
        template_key=opt_profile.get("template", "executive"),
        use_ai=use_ai,
    )

    saved_version = None
    if save_version:
        saved_version = ResumeVersionService.create_version(
            version_name=version_name or parsed_jd.get("job_title") or "Optimized Resume",
            content=opt_profile,
            target_job_title=parsed_jd.get("job_title", ""),
            company=parsed_jd.get("company", ""),
            jd_id=jd_record["id"],
            jd_text=raw_jd,
            template_key=opt_profile.get("template", "executive"),
            accent_key=opt_profile.get("accent", "yellow"),
            skill_match=after_match,
            ats_report=after_ats,
            optimization_mode=opt_result["mode"],
            user_id=_current_user_id(),
        )

    return jsonify({
        "jd_id": jd_record["id"],
        "parsed_jd": parsed_jd,
        "optimized_profile": opt_profile,
        "optimization_notes": opt_result["optimization_notes"],
        "optimization_mode": opt_result["mode"],
        "guardrail_blocks": opt_result["guardrail_blocks"],
        "skill_match": after_match,
        "skill_gap": gap_report,
        "ats_before": before_ats,
        "ats_after": after_ats,
        "saved_version": saved_version,
        "ai_status": get_ai_status(),
    })


@app.route("/api/ats/score", methods=["POST"])
def api_ats_score():
    """Standalone weighted 6-dimension ATS compatibility audit."""
    payload = request.get_json(silent=True) or request.form.to_dict()
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    raw_jd = (payload.get("job_description") or "").strip()
    parsed_jd = JDParsingService.parse(raw_jd, use_ai=False) if len(raw_jd) >= 20 else None
    match_report = SkillMatchingService.match(profile, parsed_jd) if parsed_jd else None
    report = ATSScoringService.evaluate(
        profile,
        parsed_jd=parsed_jd,
        match_report=match_report,
        template_key=profile.get("template", "executive"),
    )
    return jsonify(report)


@app.route("/api/versions", methods=["GET", "POST"])
def api_versions():
    """List or create independent JD-specific resume versions scoped to current account."""
    uid = _current_user_id()
    if request.method == "GET":
        return jsonify({"versions": ResumeVersionService.list_versions(user_id=uid)})

    allowed, info = EntitlementService.check_entitlement(uid, "saved_resumes")
    if not allowed:
        return _upgrade_required_response(info)

    payload = request.get_json(silent=True) or {}
    content = CandidateProfileService.normalize_profile(payload.get("content") or payload)
    raw_jd = (payload.get("jd_text") or payload.get("job_description") or "").strip()
    parsed_jd = JDParsingService.parse(raw_jd, use_ai=False) if len(raw_jd) >= 20 else None
    match_report = SkillMatchingService.match(content, parsed_jd) if parsed_jd else {}
    ats_report = ATSScoringService.evaluate(
        content,
        parsed_jd=parsed_jd,
        match_report=match_report or None,
        template_key=content.get("template", "executive"),
    )
    version = ResumeVersionService.create_version(
        version_name=payload.get("version_name") or (parsed_jd.get("job_title") if parsed_jd else "") or content.get("title") or "Tailored Resume",
        content=content,
        target_job_title=payload.get("target_job_title") or (parsed_jd.get("job_title") if parsed_jd else "") or content.get("title", ""),
        company=payload.get("company") or (parsed_jd.get("company") if parsed_jd else ""),
        jd_text=raw_jd,
        template_key=content.get("template", "executive"),
        accent_key=content.get("accent", "yellow"),
        skill_match=match_report,
        ats_report=ats_report,
        optimization_mode=payload.get("optimization_mode", "manual"),
        user_id=uid,
    )
    return jsonify({"version": version}), 201


@app.route("/api/versions/<int:version_id>", methods=["GET", "PUT", "DELETE"])
def api_version_detail(version_id):
    """Retrieve, update, or delete an independent saved resume version owned by current account."""
    uid = _current_user_id()
    if request.method == "GET":
        ver = ResumeVersionService.get_version(version_id, user_id=uid)
        if not ver:
            return jsonify({"error": "Version not found"}), 404
        return jsonify({"version": ver})

    if request.method == "PUT":
        payload = request.get_json(silent=True) or {}
        content = CandidateProfileService.normalize_profile(payload["content"]) if isinstance(payload.get("content"), dict) else None
        ver = ResumeVersionService.update_version(
            version_id,
            content=content,
            version_name=payload.get("version_name"),
            user_id=uid,
        )
        if not ver:
            return jsonify({"error": "Version not found"}), 404
        return jsonify({"version": ver})

    deleted = ResumeVersionService.delete_version(version_id, user_id=uid)
    if not deleted:
        return jsonify({"error": "Version not found"}), 404
    return jsonify({"deleted": True, "id": version_id})


# ============================================================
# ROLE.CRAFT AI 2.0 — AI RESUME STUDIO & REST API
# ============================================================

def _ai_rate_limit_guard(endpoint_name):
    """Return a 429 JSON response when the caller exceeds the sliding-window rate limit."""
    uid = _current_user_id()
    client_ip = (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "anon")
    bucket = f"u:{uid}:{endpoint_name}" if uid else f"ip:{client_ip}:{endpoint_name}"
    allowed, retry_after = AIProviderService.check_rate(bucket)
    if not allowed:
        resp = jsonify({
            "error": f"Rate limit exceeded for {endpoint_name}. Please retry in {retry_after}s.",
            "retry_after": retry_after,
        })
        resp.status_code = 429
        resp.headers["Retry-After"] = str(retry_after)
        return resp
    return None


def _persist_job_analysis(user_id, jd_id, company, target_role, analysis_obj, mode="deterministic"):
    try:
        init_db()
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO job_analyses (user_id, jd_id, company, target_role, analysis_json, mode, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(user_id) if user_id else None,
                    int(jd_id) if jd_id else None,
                    str(company or "")[:120],
                    str(target_role or "")[:120],
                    json.dumps(analysis_obj or {}),
                    str(mode or "deterministic")[:40],
                    now,
                ),
            )
            conn.commit()
            return cur.lastrowid
    except Exception:
        return None


def _persist_ats_analysis(user_id, resume_version_id, jd_id, career_stage, report):
    try:
        init_db()
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO ats_analyses (
                    user_id, resume_version_id, jd_id, career_stage,
                    overall_score, weights_json, report_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(user_id) if user_id else None,
                    int(resume_version_id) if resume_version_id else None,
                    int(jd_id) if jd_id else None,
                    str(career_stage or "fresher")[:30],
                    float((report or {}).get("overall_score") or 0),
                    json.dumps((report or {}).get("weights") or {}),
                    json.dumps(report or {}),
                    now,
                ),
            )
            conn.commit()
            return cur.lastrowid
    except Exception:
        return None


@app.route("/ai-studio", methods=["GET"])
def ai_studio_page():
    """AI Resume Studio integrating JD Analyzer, Rewriter, Semantic ATS, Versions & Coach."""
    uid = _current_user_id()
    return render_template(
        "ai_studio.html",
        ai_status=AIProviderService.status(),
        saved_versions=ResumeVersionService.list_versions(limit=50, user_id=uid),
        saved_jds=JobDescriptionService.list_recent(limit=25),
        has_master=CandidateProfileService.get_master_profile(user_id=uid) is not None,
        valid_stages=VALID_STAGES,
        default_weights=DEFAULT_WEIGHTS,
        storage_status=get_storage_status(),
    )


@app.route("/api/ai/usage", methods=["GET"])
def api_ai_usage():
    """Return authenticated user's metadata-only AI usage summary (never exposes text or other users)."""
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    return jsonify(AIProviderService.get_usage_summary(user_id=user["id"]))


@app.route("/api/ai/analyze-job", methods=["POST"])
def api_ai_analyze_job():
    rl = _ai_rate_limit_guard("analyze-job")
    if rl:
        return rl
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "jd_analyses")
    if not allowed:
        return _upgrade_required_response(info)

    payload = request.get_json(silent=True) or request.form.to_dict()
    raw_jd = payload.get("job_description") or payload.get("jd_text") or ""
    company_override = str(payload.get("company") or "").strip()[:120]
    role_override = str(payload.get("target_role") or payload.get("job_title") or "").strip()[:120]
    career_stage = str(payload.get("career_stage") or "fresher").strip().lower()
    if career_stage not in VALID_STAGES:
        career_stage = "fresher"
    use_ai = bool(payload.get("use_ai", True))

    try:
        jd_record = JobDescriptionService.analyze_and_save(raw_jd, save=True, use_ai=use_ai)
    except JDValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    EntitlementService.record_usage(uid, "jd_analyses")

    parsed_jd = dict(jd_record["parsed"] or {})
    if company_override:
        parsed_jd["company"] = company_override
    if role_override:
        parsed_jd["job_title"] = role_override

    profile_data = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
    profile = _resolve_profile(profile_data)
    semantic_report = SemanticMatchingService.analyze(
        profile,
        raw_jd,
        parsed_jd=parsed_jd,
        career_stage=career_stage,
        use_embeddings=use_ai,
    )
    match_report = SkillMatchingService.match(profile, parsed_jd)
    mode = parsed_jd.get("analysis_mode") or (f"ai:{AIProviderService.status()['provider']}" if AIProviderService.status()["configured"] and use_ai else "deterministic")
    analysis_id = _persist_job_analysis(
        uid,
        jd_record["id"],
        parsed_jd.get("company", ""),
        parsed_jd.get("job_title", ""),
        {
            "parsed_jd": parsed_jd,
            "skill_tiers": semantic_report["skill_tiers"],
            "matched_skills": semantic_report["matched_skills"],
            "missing_mandatory": semantic_report["missing_mandatory"],
            "missing_preferred": semantic_report["missing_preferred"],
            "career_stage": career_stage,
        },
        mode=mode,
    )

    return jsonify({
        "analysis_id": analysis_id,
        "jd_id": jd_record["id"],
        "parsed_jd": parsed_jd,
        "skill_tiers": semantic_report["skill_tiers"],
        "skill_match": match_report,
        "semantic_ats": semantic_report,
        "truncated": jd_record["truncated"],
        "mode": mode,
        "ai_status": AIProviderService.status(),
    })


@app.route("/api/ai/optimize-resume", methods=["POST"])
def api_ai_optimize_resume():
    rl = _ai_rate_limit_guard("optimize-resume")
    if rl:
        return rl
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "resume_generations")
    if not allowed:
        return _upgrade_required_response(info)

    payload = request.get_json(silent=True) or request.form.to_dict()
    raw_jd = payload.get("job_description") or payload.get("jd_text") or ""
    career_stage = str(payload.get("career_stage") or "fresher").strip().lower()
    if career_stage not in VALID_STAGES:
        career_stage = "fresher"
    use_ai = bool(payload.get("use_ai", True))

    try:
        jd_record = JobDescriptionService.analyze_and_save(raw_jd, save=True, use_ai=use_ai)
    except JDValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    EntitlementService.record_usage(uid, "resume_generations")

    parsed_jd = dict(jd_record["parsed"] or {})
    if payload.get("company"):
        parsed_jd["company"] = str(payload["company"]).strip()[:120]
    if payload.get("target_role"):
        parsed_jd["job_title"] = str(payload["target_role"]).strip()[:120]

    profile_data = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
    profile = _resolve_profile(profile_data)

    before_match = SkillMatchingService.match(profile, parsed_jd)
    before_sem = SemanticMatchingService.analyze(profile, raw_jd, parsed_jd=parsed_jd, career_stage=career_stage, use_embeddings=False)
    opt_result = ResumeOptimizationService.optimize(profile, parsed_jd, before_match, use_ai=use_ai)
    opt_profile = opt_result["optimized_profile"]

    fact_validation = ResumeFactValidator.validate_resume(profile, opt_profile)
    after_match = SkillMatchingService.match(opt_profile, parsed_jd)
    after_sem = SemanticMatchingService.analyze(opt_profile, raw_jd, parsed_jd=parsed_jd, career_stage=career_stage, use_embeddings=False)
    ats_before = ATSScoringService.evaluate(profile, parsed_jd=parsed_jd, match_report=before_match, template_key=profile.get("template", "executive"))
    ats_after = ATSScoringService.evaluate(opt_profile, parsed_jd=parsed_jd, match_report=after_match, template_key=opt_profile.get("template", "executive"))

    try:
        init_db()
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO resume_optimizations (
                    user_id, resume_version_id, jd_id, section,
                    before_json, after_json, mode, blocked_count, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(uid) if uid else None,
                    None,
                    jd_record["id"],
                    "full_resume",
                    json.dumps({"summary": profile.get("summary", ""), "skills_count": len(profile.get("skills") or [])}),
                    json.dumps({"summary": opt_profile.get("summary", ""), "skills_count": len(opt_profile.get("skills") or [])}),
                    str(opt_result.get("mode") or "deterministic")[:40],
                    int(fact_validation["blocked_count"]),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
    except Exception:
        pass

    return jsonify({
        "jd_id": jd_record["id"],
        "parsed_jd": parsed_jd,
        "optimized_profile": opt_profile,
        "optimization_notes": opt_result["optimization_notes"],
        "optimization_mode": opt_result["mode"],
        "guardrail_blocks": opt_result["guardrail_blocks"],
        "fact_validation": fact_validation,
        "skill_match": after_match,
        "ats_before": ats_before,
        "ats_after": ats_after,
        "semantic_before": before_sem,
        "semantic_after": after_sem,
        "ai_status": AIProviderService.status(),
    })


@app.route("/api/ai/rewrite-summary", methods=["POST"])
def api_ai_rewrite_summary():
    rl = _ai_rate_limit_guard("rewrite-summary")
    if rl:
        return rl
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "resume_generations")
    if not allowed:
        return _upgrade_required_response(info)
    payload = request.get_json(silent=True) or {}
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    res = ResumeRewriterService.rewrite_summary(
        profile,
        jd_text=payload.get("job_description") or payload.get("jd_text") or "",
        target_role=payload.get("target_role") or "",
        user_id=uid,
        resume_version_id=payload.get("resume_version_id"),
        jd_id=payload.get("jd_id"),
    )
    EntitlementService.record_usage(uid, "resume_generations")
    return jsonify(res)


@app.route("/api/ai/rewrite-experience", methods=["POST"])
def api_ai_rewrite_experience():
    rl = _ai_rate_limit_guard("rewrite-experience")
    if rl:
        return rl
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "resume_generations")
    if not allowed:
        return _upgrade_required_response(info)
    payload = request.get_json(silent=True) or {}
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    res = ResumeRewriterService.rewrite_experience(
        profile,
        jd_text=payload.get("job_description") or payload.get("jd_text") or "",
        user_id=uid,
        resume_version_id=payload.get("resume_version_id"),
        jd_id=payload.get("jd_id"),
    )
    EntitlementService.record_usage(uid, "resume_generations")
    return jsonify(res)


@app.route("/api/ai/optimize-projects", methods=["POST"])
def api_ai_optimize_projects():
    rl = _ai_rate_limit_guard("optimize-projects")
    if rl:
        return rl
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "project_enhancements")
    if not allowed:
        return _upgrade_required_response(info)
    payload = request.get_json(silent=True) or {}
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    res = ResumeRewriterService.optimize_projects(
        profile,
        jd_text=payload.get("job_description") or payload.get("jd_text") or "",
        target_role=payload.get("target_role") or "",
        user_id=uid,
        resume_version_id=payload.get("resume_version_id"),
        jd_id=payload.get("jd_id"),
    )
    EntitlementService.record_usage(uid, "project_enhancements")
    return jsonify(res)


@app.route("/api/ai/optimize-skills", methods=["POST"])
def api_ai_optimize_skills():
    rl = _ai_rate_limit_guard("optimize-skills")
    if rl:
        return rl
    uid = _current_user_id()
    payload = request.get_json(silent=True) or {}
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    res = ResumeRewriterService.optimize_skills(
        profile,
        jd_text=payload.get("job_description") or payload.get("jd_text") or "",
        user_id=uid,
        resume_version_id=payload.get("resume_version_id"),
        jd_id=payload.get("jd_id"),
    )
    return jsonify(res)


@app.route("/api/ai/ats-analysis", methods=["POST"])
def api_ai_ats_analysis():
    rl = _ai_rate_limit_guard("ats-analysis")
    if rl:
        return rl
    uid = _current_user_id()
    payload = request.get_json(silent=True) or {}
    raw_jd = str(payload.get("job_description") or payload.get("jd_text") or "").strip()
    career_stage = str(payload.get("career_stage") or "fresher").strip().lower()
    if career_stage not in VALID_STAGES:
        career_stage = "fresher"
    custom_weights = payload.get("weights") if isinstance(payload.get("weights"), dict) else None
    ver_id = payload.get("resume_version_id")
    profile = None
    if ver_id:
        ver = ResumeVersionService.get_version(int(ver_id), user_id=uid)
        if not ver:
            return jsonify({"error": "Resume version not found."}), 404
        profile = ver["content"]
    if profile is None:
        profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)

    parsed_jd = JDParsingService.parse(raw_jd, use_ai=False) if len(raw_jd) >= 15 else None
    report = SemanticMatchingService.analyze(
        profile,
        raw_jd,
        parsed_jd=parsed_jd,
        custom_weights=custom_weights,
        career_stage=career_stage,
        use_embeddings=bool(payload.get("use_embeddings", True)),
    )
    analysis_id = _persist_ats_analysis(uid, ver_id, payload.get("jd_id"), career_stage, report)
    report["analysis_id"] = analysis_id
    return jsonify(report)


@app.route("/api/ai/generate-version", methods=["POST"])
def api_ai_generate_version():
    rl = _ai_rate_limit_guard("generate-version")
    if rl:
        return rl
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "resume_generations")
    if not allowed:
        return _upgrade_required_response(info)
    s_ok, s_info = EntitlementService.check_entitlement(uid, "saved_resumes")
    if not s_ok:
        return _upgrade_required_response(s_info)

    payload = request.get_json(silent=True) or {}
    raw_jd = str(payload.get("job_description") or payload.get("jd_text") or "").strip()
    target_role = str(payload.get("target_role") or payload.get("target_job_title") or "").strip()[:120]
    company = str(payload.get("company") or "").strip()[:100]
    version_name = str(payload.get("version_name") or "").strip()[:120]
    career_stage = str(payload.get("career_stage") or "fresher").strip().lower()
    use_ai = bool(payload.get("use_ai", True))

    profile_data = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
    profile = _resolve_profile(profile_data)

    jd_id = None
    if len(raw_jd) >= 20:
        try:
            jd_record = JobDescriptionService.analyze_and_save(raw_jd, save=True, use_ai=use_ai)
            jd_id = jd_record["id"]
            parsed_jd = dict(jd_record["parsed"] or {})
        except JDValidationError as exc:
            return jsonify({"error": str(exc)}), 400
    else:
        parsed_jd = {"job_title": target_role or profile.get("title") or "Target Role", "company": company}

    if company:
        parsed_jd["company"] = company
    if target_role:
        parsed_jd["job_title"] = target_role

    if isinstance(payload.get("content"), dict):
        opt_profile = CandidateProfileService.normalize_profile(payload["content"])
        opt_mode = "manual_edited"
        opt_notes = ["Saved user-reviewed resume version from AI Resume Studio."]
    else:
        before_match = SkillMatchingService.match(profile, parsed_jd)
        opt_result = ResumeOptimizationService.optimize(profile, parsed_jd, before_match, use_ai=use_ai)
        opt_profile = opt_result["optimized_profile"]
        opt_mode = opt_result["mode"]
        opt_notes = opt_result["optimization_notes"]

    fact_validation = ResumeFactValidator.validate_resume(profile, opt_profile)
    match_report = SkillMatchingService.match(opt_profile, parsed_jd)
    ats_report = ATSScoringService.evaluate(
        opt_profile,
        parsed_jd=parsed_jd,
        match_report=match_report,
        template_key=payload.get("template_key") or opt_profile.get("template", "executive"),
    )
    sem_report = SemanticMatchingService.analyze(opt_profile, raw_jd, parsed_jd=parsed_jd, career_stage=career_stage, use_embeddings=False)
    ats_report["semantic_score"] = sem_report["overall_score"]

    EntitlementService.record_usage(uid, "resume_generations")
    version = ResumeVersionService.create_version(
        version_name=version_name or f"{parsed_jd.get('job_title') or 'Tailored'} Resume",
        content=opt_profile,
        target_job_title=parsed_jd.get("job_title", target_role),
        company=parsed_jd.get("company", company),
        jd_id=jd_id,
        jd_text=raw_jd,
        template_key=payload.get("template_key") or opt_profile.get("template", "executive"),
        accent_key=payload.get("accent_key") or opt_profile.get("accent", "yellow"),
        skill_match=match_report,
        ats_report=ats_report,
        optimization_mode=opt_mode,
        user_id=uid,
    )
    return jsonify({
        "version": version,
        "fact_validation": fact_validation,
        "optimization_notes": opt_notes,
        "semantic_ats": sem_report,
    }), 201


@app.route("/api/resume-versions", methods=["GET", "POST"])
def api_resume_versions_collection():
    """RESTful collection endpoint aliasing /api/versions for RoleCraft AI 2.0 contracts."""
    return api_versions()


@app.route("/api/resume-versions/<int:version_id>", methods=["GET", "PUT", "DELETE"])
def api_resume_versions_item(version_id):
    """RESTful item endpoint aliasing /api/versions/<id> with strict user ownership checks."""
    return api_version_detail(version_id)


@app.route("/api/ai/career-coach", methods=["POST"])
def api_ai_career_coach():
    rl = _ai_rate_limit_guard("career-coach")
    if rl:
        return rl
    uid = _current_user_id()
    payload = request.get_json(silent=True) or {}
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    try:
        res = CareerCoachService.respond(
            question=payload.get("question") or payload.get("message") or "",
            profile=profile,
            jd_text=payload.get("job_description") or payload.get("jd_text") or "",
            target_role=payload.get("target_role") or "",
            company=payload.get("company") or "",
            career_stage=payload.get("career_stage") or "fresher",
            history=payload.get("history") if isinstance(payload.get("history"), list) else [],
            user_id=uid,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(res)


@app.route("/api/ai/effectiveness-tips", methods=["POST"])
def api_ai_effectiveness_tips():
    """Return accurate, optimistic, draft-specific Gemini AI tips for the Builder's Effectiveness panel."""
    rl = _ai_rate_limit_guard("effectiveness-tips")
    if rl:
        return rl
    uid = _current_user_id()
    payload = request.get_json(silent=True) or {}
    ctx = _build_resume_context(payload)
    analysis = ctx["analysis"]
    raw_jd = str(payload.get("job_description") or "").strip()
    skills_list = ctx["skills_list"]
    exp_count = len(ctx["experience_items"])
    proj_count = len(ctx["project_items"])
    edu_count = len(ctx["education_items"])
    sum_wc = len(ctx["summary"].split())

    draft_snapshot = {
        "has_name": bool(ctx["name"]),
        "title": ctx["title"],
        "has_contact": bool(ctx["email"] and ctx["phone"]),
        "has_links": bool(ctx["linkedin"] or ctx["portfolio"]),
        "summary_words": sum_wc,
        "summary_excerpt": ctx["summary"][:450],
        "skills": skills_list[:25],
        "experience_count": exp_count,
        "experience_preview": [
            {"role": e.get("role", ""), "company": e.get("company", ""), "dates": e.get("dates", ""), "highlights": e.get("highlights", "")[:220]}
            for e in ctx["experience_items"][:3]
        ],
        "projects_count": proj_count,
        "projects_preview": [
            {"name": pr.get("name", ""), "tech": pr.get("tech", ""), "highlights": pr.get("highlights", "")[:220]}
            for pr in ctx["project_items"][:3]
        ],
        "education_count": edu_count,
        "certifications_count": len(ctx["certifications"]),
        "template": ctx["template_key"],
        "score": analysis.get("score", 0),
        "label": analysis.get("label", ""),
        "jd_matched": (analysis.get("jd_match") or {}).get("matched", [])[:12],
        "jd_missing": (analysis.get("jd_match") or {}).get("missing", [])[:10],
    }

    if AIProviderService.status()["configured"]:
        sys_prompt = (
            "You are RoleCraft AI Resume Advisor — accurate, specific, warm, and encouraging. "
            "Inspect ONLY the real resume draft snapshot and optional target JD excerpt below. "
            "NEVER fabricate skills, employers, certifications, or fake numbers. "
            "Point out exact, practical improvements tailored to THIS draft's current state "
            "(e.g. if draft is nearly blank, warmly guide the first 3 sections to fill first; "
            "if draft is populated, give razor-sharp content, keyword, and phrasing tips). "
            "Return STRICT JSON only:\n"
            "{\n"
            "  \"headline\": \"Encouraging 1-sentence summary of the draft right now\",\n"
            "  \"quick_win\": \"Single fastest 30-second edit to improve the score\",\n"
            "  \"tips\": [\n"
            "    {\"section\": \"Identity|Summary|Skills|Projects|Experience|Education|Formatting|JD Match\", \"impact\": \"High|Quick Win|Medium\", \"tip\": \"Concrete accurate action\"}\n"
            "  ]\n"
            "}"
        )
        user_prompt = f"DRAFT_SNAPSHOT:\n{json.dumps(draft_snapshot)}\n"
        if raw_jd:
            user_prompt += f"\nTARGET_JD_EXCERPT:\n{raw_jd[:2000]}"

        ai_data, meta = AIProviderService.complete_json(
            sys_prompt,
            user_prompt,
            validator=lambda d: isinstance(d.get("headline"), str) and isinstance(d.get("tips"), list) and len(d["tips"]) >= 1,
            user_id=uid,
            endpoint="/api/ai/effectiveness-tips",
            timeout=20,
        )
        if ai_data and meta.get("used_ai"):
            clean_tips = []
            for t in (ai_data.get("tips") or [])[:5]:
                if not isinstance(t, dict) or not str(t.get("tip") or "").strip():
                    continue
                clean_tips.append({
                    "section": str(t.get("section") or "General").strip()[:28],
                    "impact": str(t.get("impact") or "Medium").strip()[:16],
                    "tip": str(t["tip"]).strip()[:240],
                })
            if clean_tips:
                return jsonify({
                    "headline": str(ai_data["headline"]).strip()[:220],
                    "quick_win": str(ai_data.get("quick_win") or "").strip()[:220],
                    "tips": clean_tips,
                    "score": analysis.get("score", 0),
                    "mode": f"ai:{meta['provider']}",
                    "model": meta.get("model"),
                })

    # Smart, accurate local fallback tailored directly to what is actually present/missing
    local_tips = []
    if not (ctx["name"] and ctx["email"] and ctx["phone"]):
        local_tips.append({"section": "Identity", "impact": "Quick Win", "tip": "Add your full name, email, and phone number in section 02 so recruiters can reach you instantly."})
    if sum_wc < 20:
        local_tips.append({"section": "Summary", "impact": "High", "tip": f"Write a crisp 35–65 word pitch (currently {sum_wc} words) naming your target role and top 3 real strengths."})
    elif sum_wc > 95:
        local_tips.append({"section": "Summary", "impact": "Quick Win", "tip": f"Trim your summary slightly from {sum_wc} to 50–80 words so it reads effortlessly in 5 seconds."})
    if len(skills_list) < 6:
        local_tips.append({"section": "Skills", "impact": "High", "tip": f"List 8–14 core skills you truly know (currently {len(skills_list)}) so ATS keyword checks spot your real range."})
    if proj_count < 2:
        local_tips.append({"section": "Projects", "impact": "High", "tip": "Add 2+ projects detailing what you built, the tools you used, and a real outcome or challenge solved."})
    if not exp_count and proj_count == 0:
        local_tips.append({"section": "Experience", "impact": "Medium", "tip": "Add internships, hackathons, or academic projects with consistent dates (e.g. '2024 - 2025')."})
    if not raw_jd:
        local_tips.append({"section": "JD Match", "impact": "Quick Win", "tip": "Paste a target Job Description in section 09 to unlock exact keyword alignment and tailored tips."})
    elif (analysis.get("jd_match") or {}).get("missing"):
        miss = analysis["jd_match"]["missing"][:4]
        local_tips.append({"section": "JD Match", "impact": "High", "tip": f"If you genuinely know {', '.join(miss)}, weave them into your Skills or matching project bullets."})

    if not local_tips:
        local_tips.append({"section": "Formatting", "impact": "Quick Win", "tip": "Your draft looks super strong! Open Full Preview to double-check spacing before exporting your A4 PDF."})

    score_now = analysis.get("score", 0)
    headline = (
        "You're off to a fresh start — filling Identity, Summary, and Skills will jump your score fast!"
        if score_now < 20
        else ("Great progress! A few targeted tweaks will make this resume stand out clearly." if score_now < 75 else "Strong, clean draft — polish one or two JD highlights and you're ready to ship!")
    )
    return jsonify({
        "headline": headline,
        "quick_win": local_tips[0]["tip"],
        "tips": local_tips[:5],
        "score": score_now,
        "mode": "deterministic",
        "model": "local-smart-advisor",
    })


# ============================================================
# RESUME AUDIT & ATS INTELLIGENCE MODULE
# ============================================================

@app.route("/resume-audit", methods=["GET"])
def resume_audit_page():
    """Dedicated Resume Audit & ATS Intelligence page using existing design system."""
    uid = _current_user_id()
    return render_template(
        "resume_audit.html",
        ai_status=get_ai_status(),
        saved_versions=ResumeVersionService.list_versions(limit=30, user_id=uid),
        saved_jds=JobDescriptionService.list_recent(limit=30),
        has_master=CandidateProfileService.get_master_profile(user_id=uid) is not None,
    )


@app.route("/api/audit/jds", methods=["GET"])
def api_audit_jds():
    """Return previously analyzed job descriptions for quick selection."""
    return jsonify({"jds": JobDescriptionService.list_recent(limit=30)})


@app.route("/api/audit/analyze", methods=["POST"])
def api_audit_analyze():
    """
    Analyze an uploaded PDF/DOCX resume or a saved resume version/master profile
    against a pasted or saved Job Description.
    """
    storage_object_key = ""
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "ats_audits")
    if not allowed:
        return _upgrade_required_response(info)
    if request.files and "resume_file" in request.files and request.files["resume_file"].filename:
        f = request.files["resume_file"]
        file_bytes = f.read()
        jd_text = request.form.get("job_description", "")
        jd_id_raw = request.form.get("jd_id", "").strip()
        jd_id = int(jd_id_raw) if jd_id_raw.isdigit() else None
        use_ai = request.form.get("use_ai", "true").lower() != "false"
        try:
            parsed_resume = ResumeParserService.parse_upload(file_bytes, f.filename)
        except ResumeParseError as exc:
            return jsonify({"error": str(exc)}), 400
        if ObjectStorageService.is_configured() and file_bytes:
            try:
                obj_key = ObjectStorageService.build_resume_key(f.filename, user_id=uid)
                content_type = f.mimetype or "application/octet-stream"
                ObjectStorageService.put_object(obj_key, file_bytes, content_type=content_type)
                storage_object_key = obj_key
            except Exception:
                storage_object_key = ""
        resume_label = f.filename
        resume_source = "upload"
        resume_version_id = None
    else:
        payload = request.get_json(silent=True) or request.form.to_dict()
        jd_text = payload.get("job_description", "")
        jd_id_raw = str(payload.get("jd_id") or "").strip()
        jd_id = int(jd_id_raw) if jd_id_raw.isdigit() else None
        use_ai = bool(payload.get("use_ai", True))
        ver_id_raw = str(payload.get("resume_version_id") or "").strip()
        ver_id = int(ver_id_raw) if ver_id_raw.isdigit() else None

        if ver_id:
            ver = ResumeVersionService.get_version(ver_id, user_id=_current_user_id())
            if not ver:
                return jsonify({"error": "Selected resume version not found."}), 404
            parsed_resume = ResumeParserService.parse_structured(ver["content"], label=ver["version_name"])
            resume_label = ver["version_name"]
            resume_source = "saved_version"
            resume_version_id = ver["id"]
        elif payload.get("use_master"):
            saved = CandidateProfileService.get_master_profile(user_id=_current_user_id())
            if not saved:
                return jsonify({"error": "No master profile saved yet. Save one in Builder first or upload a PDF/DOCX."}), 400
            parsed_resume = ResumeParserService.parse_structured(saved["profile"], label="Master Profile")
            resume_label = "Master Profile"
            resume_source = "master_profile"
            resume_version_id = None
        else:
            return jsonify({"error": "Upload a PDF/DOCX resume or select a saved resume to audit."}), 400

    report = ResumeAuditService.run_audit(
        parsed_resume=parsed_resume,
        resume_label=resume_label,
        resume_source=resume_source,
        jd_text=jd_text,
        jd_id=jd_id,
        resume_version_id=resume_version_id,
        use_ai=use_ai,
        storage_object_key=storage_object_key,
        user_id=uid,
    )
    EntitlementService.record_usage(uid, "ats_audits")
    return jsonify({"report": report, "ai_status": get_ai_status()})


@app.route("/api/audit/optimize", methods=["POST"])
def api_audit_optimize():
    """Apply selected audit recommendations, create new version, and re-audit."""
    payload = request.get_json(silent=True) or {}
    report_id = payload.get("report_id")
    if not report_id:
        return jsonify({"error": "report_id is required."}), 400
    selected_ids = payload.get("selected_recommendations") or []
    use_ai = bool(payload.get("use_ai", True))
    try:
        result = ResumeAuditService.optimize_from_report(
            int(report_id),
            selected_rec_ids=selected_ids,
            use_ai=use_ai,
            user_id=_current_user_id(),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    return jsonify(result)


@app.route("/api/audit/reports", methods=["GET"])
def api_audit_reports():
    """List saved Resume Audit reports scoped to current account."""
    return jsonify({"reports": AuditReportService.list_reports(limit=30, user_id=_current_user_id())})


@app.route("/api/audit/reports/<int:report_id>", methods=["GET", "DELETE"])
def api_audit_report_detail(report_id):
    """Retrieve or delete a saved Resume Audit report scoped to current account."""
    uid = _current_user_id()
    if request.method == "DELETE":
        obj_key = AuditReportService.get_storage_key(report_id, user_id=uid)
        ok = AuditReportService.delete_report(report_id, user_id=uid)
        if not ok:
            return jsonify({"error": "Audit report not found."}), 404
        if obj_key and ObjectStorageService.is_configured():
            try:
                ObjectStorageService.delete_object(obj_key)
            except Exception:
                pass
        return jsonify({"deleted": True, "id": report_id})

    rep = AuditReportService.get_report(report_id, user_id=uid)
    if not rep:
        return jsonify({"error": "Audit report not found."}), 404
    return jsonify({"report": rep})


@app.route("/api/audit/reports/<int:report_id>/file", methods=["GET"])
def api_audit_report_file(report_id):
    """Redirect owner to a short-lived presigned private Neon Object Storage URL, or serve extracted text fallback."""
    uid = _current_user_id()
    rep = AuditReportService.get_report(report_id, user_id=uid)
    if not rep:
        return jsonify({"error": "Audit report not found."}), 404
    obj_key = rep.get("storage_object_key", "")
    if obj_key and ObjectStorageService.is_configured():
        try:
            signed_url = ObjectStorageService.presign_get_url(obj_key, expires_in=300)
            return redirect(signed_url, code=302)
        except Exception:
            pass
    # Fallback: serve extracted text so audited resume content is always viewable
    raw_text = rep.get("resume_text") or ""
    if raw_text:
        fname = safe_filename(rep.get("resume_label") or "resume") + "_extracted.txt"
        resp = make_response(raw_text)
        resp.headers["Content-Type"] = "text/plain; charset=utf-8"
        resp.headers["Content-Disposition"] = f'inline; filename="{fname}"'
        return resp
    return jsonify({"error": "No stored file or extracted text available for this audit report."}), 404


@app.route("/terms", methods=["GET"])
def terms_page():
    """Terms of Service page."""
    return render_template("terms.html")


@app.route("/privacy", methods=["GET"])
def privacy_page():
    """Privacy Policy page."""
    return render_template("privacy.html")


@app.route("/contact", methods=["GET"])
def contact_page():
    """Effective Contact page with Gmail, Outlook, Default Mail App, and copy options."""
    return render_template("contact.html")


# ============================================================
# ROLE.CRAFT 2.0 — CAREER INTELLIGENCE SUITE PAGES & APIS
# ============================================================

@app.route("/career-hub", methods=["GET"])
def career_hub_page():
    return render_template(
        "career_hub.html",
        ai_status=get_ai_status(),
        valid_statuses=VALID_STATUSES,
    )


@app.route("/pricing", methods=["GET"])
def pricing_page():
    if not is_payments_enabled():
        return redirect("/")
    user = _current_user()
    uid = user["id"] if user else None
    return render_template(
        "pricing.html",
        plans=EntitlementService.list_plans(active_only=True),
        subscription=EntitlementService.get_active_subscription(uid),
        usage=EntitlementService.get_usage_summary(uid),
        gateway=PaymentService.get_gateway_status(),
        billing_history=PaymentService.get_billing_history(uid) if uid else [],
    )


@app.route("/account", methods=["GET"])
def account_page():
    user = _current_user()
    uid = user["id"] if user else None
    return render_template(
        "account.html",
        subscription=EntitlementService.get_active_subscription(uid),
        usage=EntitlementService.get_usage_summary(uid),
        billing_history=PaymentService.get_billing_history(uid) if uid else [],
        resume_history=ResumeVersionService.list_versions(limit=50, user_id=uid) if uid else [],
        audit_history=AuditReportService.list_reports(limit=30, user_id=uid) if uid else [],
        storage_status=get_storage_status(),
    )


@app.route("/admin", methods=["GET"])
def admin_page():
    user = _current_user()
    if not user or user.get("role") != "admin":
        return render_template("admin.html", authorized=False, overview=None, plans=[]), 403
    return render_template(
        "admin.html",
        authorized=True,
        overview=AdminAnalyticsService.get_overview(),
        plans=EntitlementService.list_plans(active_only=False),
    )


# --- Career Intelligence Endpoints ---
@app.route("/api/truth-check", methods=["POST"])
def api_truth_check():
    payload = request.get_json(silent=True) or {}
    resume_text = payload.get("resume_text", "")
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    if not resume_text:
        return jsonify({"error": "Paste resume text or claims to verify."}), 400
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "truth_checks")
    if not allowed:
        return _upgrade_required_response(info)
    res = ResumeTruthService.verify(resume_text, profile)
    EntitlementService.record_usage(uid, "truth_checks")
    return jsonify(res)


@app.route("/api/project-enhance", methods=["POST"])
def api_project_enhance():
    payload = request.get_json(silent=True) or {}
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "project_enhancements")
    if not allowed:
        return _upgrade_required_response(info)
    try:
        res = ProjectEnhancementService.enhance(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    EntitlementService.record_usage(uid, "project_enhancements")
    return jsonify(res)


@app.route("/api/recruiter-simulate", methods=["POST"])
def api_recruiter_simulate():
    payload = request.get_json(silent=True) or {}
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    return jsonify(RecruiterPerspectiveService.simulate(profile, payload.get("job_description", "")))


@app.route("/api/linkedin-optimize", methods=["POST"])
def api_linkedin_optimize():
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "linkedin_analyses")
    if not allowed:
        return _upgrade_required_response(info)
    payload = request.get_json(silent=True) or {}
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    res = LinkedInOptimizerService.optimize(profile, payload.get("target_role", ""))
    EntitlementService.record_usage(uid, "linkedin_analyses")
    return jsonify(res)


@app.route("/api/github-analyze", methods=["POST"])
def api_github_analyze():
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "github_analyses")
    if not allowed:
        return _upgrade_required_response(info)
    payload = request.get_json(silent=True) or {}
    try:
        res = GitHubAnalyzerService.analyze(payload.get("github_url", ""))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    EntitlementService.record_usage(uid, "github_analyses")
    return jsonify(res)


@app.route("/api/career-gap", methods=["POST"])
def api_career_gap():
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "career_gap_analyses")
    if not allowed:
        return _upgrade_required_response(info)
    payload = request.get_json(silent=True) or {}
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    res = CareerGapService.analyze(profile, payload.get("target_role", ""), payload.get("job_description", ""))
    EntitlementService.record_usage(uid, "career_gap_analyses")
    return jsonify(res)


@app.route("/api/interview/questions", methods=["POST"])
def api_interview_questions():
    uid = _current_user_id()
    allowed, info = EntitlementService.check_entitlement(uid, "interview_sessions")
    if not allowed:
        return _upgrade_required_response(info)
    payload = request.get_json(silent=True) or {}
    profile = _resolve_profile(payload.get("profile") if isinstance(payload.get("profile"), dict) else payload)
    try:
        q_count = int(payload.get("count", 8))
    except (TypeError, ValueError):
        q_count = 8
    qs = InterviewSimulatorService.generate_questions(
        payload.get("role_title", "Software Engineer"),
        payload.get("company", ""),
        payload.get("experience_level", "fresher"),
        payload.get("interview_type", "technical"),
        profile=profile,
        jd_text=payload.get("job_description", ""),
        count=q_count,
    )
    EntitlementService.record_usage(uid, "interview_sessions")
    return jsonify({"questions": qs})


@app.route("/api/interview/evaluate", methods=["POST"])
def api_interview_evaluate():
    payload = request.get_json(silent=True) or {}
    res = InterviewSimulatorService.evaluate_and_save(
        payload.get("role_title", "Software Engineer"),
        payload.get("company", ""),
        payload.get("experience_level", "fresher"),
        payload.get("interview_type", "technical"),
        payload.get("qa_pairs") or [],
        user_id=_current_user_id(),
    )
    return jsonify(res)


# --- Application Tracker Endpoints ---
@app.route("/api/applications", methods=["GET", "POST"])
def api_applications():
    uid = _current_user_id()
    if request.method == "GET":
        return jsonify(ApplicationTrackerService.list_applications(user_id=uid))
    allowed, info = EntitlementService.check_entitlement(uid, "applications")
    if not allowed:
        return _upgrade_required_response(info)
    payload = request.get_json(silent=True) or {}
    try:
        item = ApplicationTrackerService.create(payload, user_id=uid)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"application": item}), 201


@app.route("/api/applications/<int:app_id>", methods=["PUT", "DELETE"])
def api_application_detail(app_id):
    uid = _current_user_id()
    if request.method == "DELETE":
        ok = ApplicationTrackerService.delete(app_id, user_id=uid)
        return (jsonify({"deleted": True}), 200) if ok else (jsonify({"error": "Not found"}), 404)
    payload = request.get_json(silent=True) or {}
    try:
        updated = ApplicationTrackerService.update_status(
            app_id, payload.get("status", "Interested"), payload.get("notes"), payload.get("interview_date"), user_id=uid
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return (jsonify({"application": updated}), 200) if updated else (jsonify({"error": "Not found"}), 404)


# --- Auth Endpoints ---
@app.route("/api/auth/register", methods=["POST"])
def api_auth_register():
    payload = request.get_json(silent=True) or {}
    try:
        user = AuthService.register(payload.get("email"), payload.get("password"), payload.get("full_name", ""))
    except AuthError as exc:
        return jsonify({"error": str(exc)}), 400
    session.permanent = True
    session["user_id"] = user["id"]
    g._cached_user = user
    return jsonify({"user": user}), 201


@app.route("/api/auth/login", methods=["POST"])
def api_auth_login():
    payload = request.get_json(silent=True) or {}
    try:
        user = AuthService.authenticate(payload.get("email"), payload.get("password"))
    except AuthError as exc:
        return jsonify({"error": str(exc)}), 401
    session.permanent = True
    session["user_id"] = user["id"]
    g._cached_user = user
    return jsonify({"user": user})


@app.route("/api/auth/logout", methods=["POST"])
def api_auth_logout():
    session.clear()
    g._cached_user = None
    return jsonify({"logged_out": True})


@app.route("/api/auth/send-verification", methods=["POST"])
def api_auth_send_verification():
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    try:
        res = AuthService.issue_verification_code(user["id"])
    except AuthError as exc:
        return jsonify({"error": str(exc)}), 400
    if res.get("already_verified"):
        return jsonify({"already_verified": True, "sent": False})
    if not res.get("sent"):
        return jsonify({"sent": False, "error": res.get("reason") or "Verification email could not be sent."}), 503
    return jsonify({"sent": True, "message": "Verification code sent to your email."})


@app.route("/api/auth/verify-email", methods=["POST"])
def api_auth_verify_email():
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    payload = request.get_json(silent=True) or {}
    try:
        updated = AuthService.verify_email_code(user["id"], payload.get("code", ""))
    except AuthError as exc:
        return jsonify({"error": str(exc)}), 400
    g._cached_user = updated
    return jsonify({"verified": True, "user": updated})


@app.route("/api/account/export", methods=["GET"])
def api_account_export():
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    return jsonify(AuthService.export_user_data(user["id"]))


@app.route("/api/account/delete", methods=["DELETE"])
def api_account_delete():
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    AuthService.delete_account(user["id"])
    session.clear()
    return jsonify({"deleted": True})


# --- Subscription & Razorpay Payment Endpoints ---
@app.route("/api/plans", methods=["GET"])
def api_plans():
    if not is_payments_enabled():
        return jsonify({"enabled": False, "plans": [], "gateway": {"configured": False, "mode": "disabled"}})
    return jsonify({"enabled": True, "plans": EntitlementService.list_plans(active_only=True), "gateway": PaymentService.get_gateway_status()})


@app.route("/api/payments/create-order", methods=["POST"])
def api_payments_create_order():
    if not is_payments_enabled():
        return jsonify({"error": "Payment plans are temporarily disabled during development."}), 503
    user = _current_user()
    if not user:
        return jsonify({"error": "Please sign in first to upgrade your plan."}), 401
    payload = request.get_json(silent=True) or {}
    try:
        order = PaymentService.create_order(user["id"], payload.get("plan_code"), payload.get("billing_cycle", "monthly"))
    except PaymentError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        return jsonify({"error": "Payment gateway request failed. No charge was made."}), 502
    return jsonify(order)


@app.route("/api/payments/verify", methods=["POST"])
def api_payments_verify():
    if not is_payments_enabled():
        return jsonify({"error": "Payment plans are temporarily disabled during development."}), 503
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    payload = request.get_json(silent=True) or {}
    try:
        res = PaymentService.verify_and_activate(
            user["id"],
            payload.get("razorpay_order_id", ""),
            payload.get("razorpay_payment_id", ""),
            payload.get("razorpay_signature", ""),
        )
    except PaymentError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(res)


@app.route("/api/webhooks/razorpay", methods=["POST"])
def api_webhooks_razorpay():
    sig = request.headers.get("X-Razorpay-Signature", "")
    ev_id = request.headers.get("X-Razorpay-Event-Id", "")
    try:
        res = PaymentService.handle_webhook(request.get_data(), sig, event_id=ev_id)
    except PaymentError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(res)


@app.route("/api/subscription/cancel", methods=["POST"])
def api_subscription_cancel():
    if not is_payments_enabled():
        return jsonify({"error": "Payment plans are temporarily disabled during development."}), 503
    user = _current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    sub = PaymentService.cancel_subscription(user["id"])
    return jsonify({"subscription": sub})


# --- Admin Endpoints (strict RBAC) ---
@app.route("/api/admin/overview", methods=["GET"])
def api_admin_overview():
    user = _current_user()
    if not user or user.get("role") != "admin":
        return jsonify({"error": "Admin access required."}), 403
    return jsonify(AdminAnalyticsService.get_overview())


@app.route("/api/admin/plans/<code>", methods=["PUT"])
def api_admin_update_plan(code):
    user = _current_user()
    if not user or user.get("role") != "admin":
        return jsonify({"error": "Admin access required."}), 403
    payload = request.get_json(silent=True) or {}
    try:
        plan = EntitlementService.update_plan(
            code,
            daily_price_inr=payload.get("daily_price_inr"),
            monthly_price_inr=payload.get("monthly_price_inr"),
            yearly_price_inr=payload.get("yearly_price_inr"),
            limits=payload.get("limits"),
            features=payload.get("features"),
            admin_user_id=user["id"],
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"plan": plan})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
