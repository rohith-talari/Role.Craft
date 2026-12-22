"""
ResumeRecommendationService — Builds selectable, prioritized, factually-grounded
recommendations from JD compatibility + ATS validation reports.
"""

from services.ai_client import generate_json
from services.prompts import SKILL_GAP_ANALYSIS_SYSTEM, build_skill_gap_prompt


class ResumeRecommendationService:
    """Produces selectable recommendations that users can apply during optimization."""

    @staticmethod
    def generate(jd_compat, ats_val, parsed_jd=None, use_ai=False):
        recs = []

        def add(rec_id, category, severity, title, action, default_selected=True):
            recs.append({
                "id": rec_id,
                "category": category,
                "severity": severity,
                "title": title,
                "action": action,
                "selected": default_selected,
            })

        if ats_val.get("ocr_needed"):
            add(
                "fix_ocr", "Parsing", "critical",
                "Export as text-based PDF/DOCX",
                "Your uploaded PDF appears scanned/image-based. Re-export directly from Word, Google Docs, or Rolecraft so text is selectable.",
                True,
            )

        for err in ats_val.get("critical_errors", []):
            if "Contact" in err["category"]:
                add("fix_contact", "Structure", "critical", "Expose contact details in main body", err["message"], True)
            elif "text boxes" in err["category"].lower():
                add("remove_textboxes", "Formatting", "critical", "Remove text boxes", err["message"], True)

        if any("Summary" in w for w in (jd_compat or {}).get("weak_sections", [])):
            add(
                "improve_summary", "Content", "high",
                "Improve professional summary",
                "Align your opening 2–3 sentence summary directly with the target role using only verified skills and facts.",
                True,
            )

        if (jd_compat or {}).get("matched_skills"):
            add(
                "prioritize_skills", "Keywords", "high",
                "Prioritize relevant technical skills",
                f"Move verified matching skills ({', '.join(jd_compat['matched_skills'][:6])}) to the front of your Skills section.",
                True,
            )

        if (jd_compat or {}).get("relevant_projects") or any("Projects" in w for w in (jd_compat or {}).get("weak_sections", [])):
            add(
                "reorder_projects", "Projects", "medium",
                "Highlight & reorder matching projects",
                "Place projects that demonstrate the JD's core technologies first and clarify your specific technical contribution.",
                True,
            )

        kw_rep = (jd_compat or {}).get("keyword_report") or {}
        if kw_rep.get("weak_phrases"):
            add(
                "strengthen_bullets", "Content", "medium",
                "Strengthen weak bullet points",
                f"Replace passive openers ({', '.join(kw_rep['weak_phrases'][:3])}) with action verbs without inventing metrics.",
                True,
            )

        if (jd_compat or {}).get("missing_skills"):
            add(
                "review_missing_keywords", "Keywords", "medium",
                "Review missing JD keywords (only add if verified)",
                f"Not detected in resume text: {', '.join(jd_compat['missing_skills'][:6])}. Add only those you genuinely have hands-on experience with.",
                False,
            )

        for issue in ats_val.get("issues", []):
            if "Single-column" in issue["category"]:
                add("single_column_export", "Formatting", "medium", "Switch to single-column ATS template", "Export using the Executive ATS single-column template for maximum parser reliability.", True)
            elif "tables" in issue["category"].lower():
                add("avoid_tables", "Formatting", "medium", "Remove layout tables", "Use clean single-column sections instead of Word/PDF layout tables.", True)
            elif "Spelling" in issue["category"]:
                add("fix_spelling", "Content", "medium", "Fix flagged spelling issues", issue["message"], True)

        # Optional validated AI synthesis (adds at most 2 concise tips)
        if use_ai and parsed_jd and jd_compat:
            ai_data, ai_meta = generate_json(
                SKILL_GAP_ANALYSIS_SYSTEM,
                build_skill_gap_prompt(
                    parsed_jd.get("job_title", "Target Role"),
                    jd_compat.get("missing_skills", [])[:5],
                    [p["skill"] for p in jd_compat.get("preferred_skills", []) if p.get("status") != "exact"][:4],
                    jd_compat.get("semantic_matches", [])[:4],
                ),
                validator=lambda d: isinstance(d.get("recommendations"), list),
                endpoint="/api/audit/recommendations",
            )
            if ai_data and ai_meta.get("used_ai"):
                for i, text in enumerate(ai_data["recommendations"][:2]):
                    clean = str(text).strip()
                    if clean:
                        add(f"ai_rec_{i}", "AI Insight", "medium", "Tailoring suggestion", clean, False)

        return recs
