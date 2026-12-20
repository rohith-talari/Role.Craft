"""
ResumeAuditService — Orchestrates independent Resume Audit workflows:
1. Analyze uploaded PDF/DOCX or saved resume against a JD (or standalone ATS-only audit)
2. Produce TWO independent scores: JD Compatibility Score + ATS Compatibility Score
3. Persist full audit report in SQLite
4. Optimize My Resume: apply selected recommendations without overwriting original/master,
   save a new independent version, re-run full audit, and return before-and-after comparison.
"""

from services.resume_parser_service import ResumeParserService
from services.job_description_service import JobDescriptionService, JDValidationError
from services.jd_parsing_service import JDParsingService
from services.keyword_analysis_service import KeywordAnalysisService
from services.jd_compatibility_service import JDCompatibilityService
from services.ats_validation_service import ATSValidationService
from services.resume_recommendation_service import ResumeRecommendationService
from services.resume_optimization_service import ResumeOptimizationService
from services.resume_version_service import ResumeVersionService
from services.candidate_profile_service import CandidateProfileService
from services.audit_report_service import AuditReportService


def _parsed_resume_to_profile(parsed_resume, fallback_master=None):
    """Build an editable structured profile from a parsed upload without fabricating facts."""
    if parsed_resume.get("structured_profile"):
        return CandidateProfileService.normalize_profile(parsed_resume["structured_profile"])

    sec = parsed_resume.get("sections") or {}
    contact = parsed_resume.get("contact") or {}
    master = fallback_master or {}

    return CandidateProfileService.normalize_profile({
        "template": "executive",
        "accent": "yellow",
        "name": contact.get("name") or master.get("name", ""),
        "title": master.get("title", ""),
        "email": contact.get("email") or master.get("email", ""),
        "phone": contact.get("phone") or master.get("phone", ""),
        "location": master.get("location", ""),
        "linkedin": contact.get("linkedin") or master.get("linkedin", ""),
        "portfolio": contact.get("portfolio") or master.get("portfolio", ""),
        "summary": sec.get("summary") or "",
        "skills": parsed_resume.get("skills") or [],
        "experience": [{"role": "Experience", "company": "", "location": "", "dates": "", "highlights": sec.get("experience", "")}]
            if sec.get("experience") else [],
        "projects": [{"name": "Projects", "tech": "", "link": "", "highlights": sec.get("projects", "")}]
            if sec.get("projects") else [],
        "education": [{"degree": sec.get("education", ""), "school": "", "dates": "", "details": ""}]
            if sec.get("education") else [],
        "certifications": sec.get("certifications", ""),
        "languages": sec.get("languages", ""),
    })


class ResumeAuditService:
    """High-level coordinator for Resume Audit & ATS Intelligence."""

    @staticmethod
    def run_audit(parsed_resume, resume_label, resume_source="upload", jd_text="", jd_id=None, resume_version_id=None, use_ai=True, storage_object_key="", user_id=None):
        clean_jd = (jd_text or "").strip()
        parsed_jd = None
        saved_jd_id = jd_id

        if jd_id and not clean_jd:
            jd_rec = JobDescriptionService.get_by_id(jd_id)
            if jd_rec:
                clean_jd = jd_rec["raw_text"]
                parsed_jd = jd_rec["parsed"]

        if clean_jd and parsed_jd is None:
            try:
                jd_rec = JobDescriptionService.analyze_and_save(clean_jd, save=True, use_ai=use_ai)
                parsed_jd = jd_rec["parsed"]
                saved_jd_id = jd_rec["id"]
            except JDValidationError:
                parsed_jd = JDParsingService.parse(clean_jd, use_ai=False) if len(clean_jd) >= 10 else None

        kw_report = KeywordAnalysisService.analyze(
            parsed_resume.get("raw_text", ""),
            (parsed_jd or {}).get("ats_keywords") or [],
        )
        ats_val = ATSValidationService.evaluate(parsed_resume, keyword_report=kw_report)
        jd_compat = JDCompatibilityService.evaluate(parsed_resume, parsed_jd) if parsed_jd else None
        recommendations = ResumeRecommendationService.generate(jd_compat, ats_val, parsed_jd=parsed_jd, use_ai=use_ai)

        # Save slim parsed summary (avoid bloating DB with duplicate raw bytes)
        slim_parsed = {
            "meta": parsed_resume.get("meta", {}),
            "contact": parsed_resume.get("contact", {}),
            "detected_headings": parsed_resume.get("detected_headings", []),
            "skills": parsed_resume.get("skills", []),
            "sections": parsed_resume.get("sections", {}),
            "word_count": parsed_resume.get("word_count", 0),
        }
        if parsed_resume.get("structured_profile"):
            slim_parsed["structured_profile"] = parsed_resume["structured_profile"]

        report = AuditReportService.save_report(
            resume_label=resume_label,
            resume_source=resume_source,
            resume_text=parsed_resume.get("raw_text", ""),
            parsed_resume=slim_parsed,
            jd_text=clean_jd,
            jd_compat=jd_compat or {"score": 0, "label": "No JD Provided", "disclaimer": "Provide a Job Description to compute JD Compatibility Score."},
            ats_val=ats_val,
            keyword_report=kw_report,
            recommendations=recommendations,
            jd_id=saved_jd_id,
            resume_version_id=resume_version_id,
            storage_object_key=storage_object_key,
            user_id=user_id,
        )
        report["parsed_jd"] = parsed_jd
        return report

    @staticmethod
    def optimize_from_report(report_id, selected_rec_ids=None, use_ai=True, user_id=None):
        report = AuditReportService.get_report(report_id, user_id=user_id)
        if not report:
            raise ValueError("Audit report not found.")

        selected = set(selected_rec_ids or [])
        saved_master = CandidateProfileService.get_master_profile(user_id=user_id)
        master_profile = saved_master["profile"] if saved_master else None
        base_profile = _parsed_resume_to_profile(report.get("parsed_resume") or {}, fallback_master=master_profile)

        # Respect user-selected single-column ATS template recommendation
        if not selected or "single_column_export" in selected:
            base_profile["template"] = "executive"

        clean_jd = report.get("jd_text") or ""
        parsed_jd = JDParsingService.parse(clean_jd, use_ai=False) if len(clean_jd) >= 15 else {"ats_keywords": [], "technical_skills": []}

        jd_compat_before = report.get("jd_compatibility") or {}
        match_before = {
            "exact_matches": jd_compat_before.get("matched_skills", []),
            "semantic_matches": jd_compat_before.get("semantic_matches", []),
            "missing_skills": jd_compat_before.get("missing_skills", []),
        }

        opt_result = ResumeOptimizationService.optimize(base_profile, parsed_jd, match_before, use_ai=use_ai)
        opt_profile = opt_result["optimized_profile"]
        # Always export optimized resume in clean single-column ATS-safe template
        if not selected or "single_column_export" in selected:
            opt_profile["template"] = "executive"

        # Save new independent version (never overwrites master or original uploaded resume!)
        ver_name = f"Audit-Optimized: {parsed_jd.get('job_title') or report.get('resume_label') or 'Resume'}"
        new_version = ResumeVersionService.create_version(
            version_name=ver_name[:120],
            content=opt_profile,
            target_job_title=parsed_jd.get("job_title", ""),
            company=parsed_jd.get("company", ""),
            jd_id=report.get("jd_id"),
            jd_text=clean_jd,
            template_key=opt_profile.get("template", "executive"),
            accent_key=opt_profile.get("accent", "yellow"),
            optimization_mode=opt_result["mode"],
            user_id=user_id,
        )

        # Re-run full independent audit on the newly optimized version
        reparsed_opt = ResumeParserService.parse_structured(opt_profile, label=new_version["version_name"])
        after_report = ResumeAuditService.run_audit(
            parsed_resume=reparsed_opt,
            resume_label=new_version["version_name"],
            resume_source="optimized_version",
            jd_text=clean_jd,
            jd_id=report.get("jd_id"),
            resume_version_id=new_version["id"],
            use_ai=False,
            user_id=user_id,
        )

        AuditReportService.link_optimized_version(report_id, new_version["id"], user_id=user_id)

        return {
            "before_report": report,
            "after_report": after_report,
            "optimized_version": new_version,
            "optimized_profile": opt_profile,
            "optimization_notes": opt_result["optimization_notes"],
            "optimization_mode": opt_result["mode"],
            "guardrail_blocks": opt_result["guardrail_blocks"],
        }
