"""
ATSScoringService — Transparent, weighted heuristic ATS compatibility engine (total = 100%):
- JD keyword coverage:       30%
- Technical skill alignment: 25%
- Project relevance:         15%
- Experience relevance:      10%
- Education alignment:        5%
- ATS formatting quality:    15%

NOTE: This is an internal heuristic estimate, NOT a guaranteed score from any ATS vendor.
"""

import re
from services.ai_client import generate_json
from services.candidate_profile_service import CandidateProfileService
from services.prompts import ATS_ANALYSIS_SYSTEM, build_ats_analysis_prompt
from services.skill_extraction_service import SkillExtractionService

DATE_RANGE_CONSISTENT_RE = re.compile(
    r"\b(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+)?(?:19\d{2}|20\d{2})\s*(?:[-–—]|to)\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+)?(?:19\d{2}|20\d{2}|present|current|now)\b",
    re.IGNORECASE,
)


def _kw_overlap_ratio(text, keywords):
    if not keywords:
        return None
    low = (text or "").lower()
    hits = 0
    for kw in keywords:
        if re.search(rf"(?<![a-z0-9]){re.escape(kw.lower())}(?![a-z0-9])", low):
            hits += 1
    return hits / len(keywords)


class ATSScoringService:
    """Calculates a transparent 6-dimension heuristic ATS compatibility report."""

    WEIGHTS = {
        "jd_keyword_coverage": 30,
        "technical_skill_alignment": 25,
        "project_relevance": 15,
        "experience_relevance": 10,
        "education_alignment": 5,
        "ats_formatting_quality": 15,
    }

    @staticmethod
    def evaluate(profile, parsed_jd=None, match_report=None, template_key="executive", pdf_text_check=None, use_ai=False):
        corpus = CandidateProfileService.build_evidence_corpus(profile)
        p = corpus["profile"]
        full_text = corpus["full_text"]
        has_jd = bool(parsed_jd and (parsed_jd.get("ats_keywords") or parsed_jd.get("technical_skills")))

        ats_kws = (parsed_jd or {}).get("ats_keywords") or []
        tech_kws = (parsed_jd or {}).get("technical_skills") or []
        edu_reqs = (parsed_jd or {}).get("educational_requirements") or []
        exp_reqs = (parsed_jd or {}).get("experience_requirements") or []

        # 1. JD Keyword Coverage (30%)
        if has_jd and ats_kws:
            cov_ratio = _kw_overlap_ratio(full_text, ats_kws)
            kw_score = round(cov_ratio * 30, 1)
            kw_expl = f"Found {round(cov_ratio * len(ats_kws))}/{len(ats_kws)} extracted JD keywords in your resume."
        else:
            # No JD provided: baseline estimate based on resume keyword richness
            detected = len(corpus["all_skills"])
            kw_score = round(min(1.0, detected / 10) * 30, 1)
            kw_expl = f"No JD attached; baseline richness scored from {detected} detected skills (target 10+)."

        # 2. Technical Skill Alignment (25%)
        if has_jd and match_report:
            exact_cnt = len(match_report.get("exact_matches") or [])
            sem_cnt = len(match_report.get("semantic_matches") or [])
            tot = max(1, match_report.get("total_required") or len(tech_kws) or 1)
            align_ratio = min(1.0, (exact_cnt + 0.35 * sem_cnt) / tot)
            skill_score = round(align_ratio * 25, 1)
            skill_expl = f"{exact_cnt} exact and {sem_cnt} related skill match(es) against {tot} required JD skills."
        else:
            cnt = len(p["skills"])
            skill_score = round(min(1.0, cnt / 8) * 25, 1)
            skill_expl = f"{cnt} skills explicitly listed (paste a JD for exact alignment scoring)."

        # 3. Project Relevance (15%)
        proj_count = len(p["projects"])
        if proj_count == 0:
            proj_score = 0.0
            proj_expl = "No projects listed. Adding 1–3 relevant projects boosts technical proof."
        elif has_jd and tech_kws:
            p_ratio = _kw_overlap_ratio(corpus["project_text"], tech_kws[:12]) or 0.0
            proj_score = round(min(1.0, 0.35 + 0.65 * min(1.0, p_ratio * 2)) * 15, 1)
            proj_expl = f"{proj_count} project(s) evaluated against JD technical keywords."
        else:
            richness = 1.0 if len(corpus["project_text"]) >= 80 else 0.65
            proj_score = round(richness * 15, 1)
            proj_expl = f"{proj_count} project(s) with clear technical descriptions."

        # 4. Experience Relevance (10%)
        exp_count = len(p["experience"])
        if exp_count == 0:
            exp_score = 0.0
            exp_expl = "No work or internship experience listed."
        elif has_jd and tech_kws:
            e_ratio = _kw_overlap_ratio(corpus["experience_text"], tech_kws[:12]) or 0.0
            exp_score = round(min(1.0, 0.4 + 0.6 * min(1.0, e_ratio * 2)) * 10, 1)
            exp_expl = f"{exp_count} role(s) aligned against JD responsibilities and stack."
        else:
            richness = 1.0 if len(corpus["experience_text"]) >= 100 else 0.65
            exp_score = round(richness * 10, 1)
            exp_expl = f"{exp_count} experience entry/entries with structured details."

        # 5. Education Alignment (5%)
        if not p["education"]:
            edu_score = 0.0
            edu_expl = "Education section is empty."
        elif edu_reqs:
            edu_low = corpus["education_text"].lower()
            matched_edu = any(
                w in edu_low
                for w in ("b.tech", "b.e", "bachelor", "b.sc", "m.tech", "master", "m.sc", "mba", "phd", "computer science", "information technology", "engineering")
            )
            edu_score = 5.0 if matched_edu else 3.0
            edu_expl = "Education aligns with degree/field mentioned in JD." if matched_edu else "Education listed; confirm degree matches JD wording."
        else:
            edu_score = 5.0
            edu_expl = "Education section present and properly structured."

        # 6. ATS Formatting Quality (15%)
        fmt_checks = []
        fmt_points = 0.0

        has_contact = bool(p["name"] and p["email"] and p["phone"])
        if has_contact:
            fmt_points += 3.0
            fmt_checks.append({"ok": True, "label": "Complete contact info (name, email, phone)"})
        else:
            fmt_checks.append({"ok": False, "label": "Add name, email, and phone number"})

        summary_wc = len(p["summary"].split())
        if 20 <= summary_wc <= 95:
            fmt_points += 2.5
            fmt_checks.append({"ok": True, "label": f"Summary readability optimal ({summary_wc} words)"})
        else:
            fmt_checks.append({"ok": False, "label": f"Target a 20–95 word summary (currently {summary_wc} words)"})

        dates_all = [e.get("dates", "") for e in p["experience"]] + [ed.get("dates", "") for ed in p["education"]]
        non_empty_dates = [d for d in dates_all if d.strip()]
        consistent_dates = sum(1 for d in non_empty_dates if DATE_RANGE_CONSISTENT_RE.search(d))
        if non_empty_dates and consistent_dates / len(non_empty_dates) >= 0.7:
            fmt_points += 2.5
            fmt_checks.append({"ok": True, "label": "Consistent date range formatting"})
        elif not non_empty_dates:
            fmt_checks.append({"ok": False, "label": "Add dates to Experience & Education (e.g. '2022 - 2026' or '2024 - Present')"})
        else:
            fmt_checks.append({"ok": False, "label": "Use consistent dates like '2022 - 2024' or '2023 - Present'"})

        std_sections = sum([bool(p["summary"]), bool(p["experience"]), bool(p["education"]), bool(p["skills"])])
        if std_sections >= 4:
            fmt_points += 2.5
            fmt_checks.append({"ok": True, "label": "All standard ATS section headings present"})
        else:
            fmt_checks.append({"ok": False, "label": f"Include all 4 core sections (Summary, Experience, Education, Skills — currently {std_sections}/4)"})

        is_single_col = template_key in ("executive", "minimal", "compact", "technical", "academic", "neubrutalist")
        if is_single_col:
            fmt_points += 2.5
            fmt_checks.append({"ok": True, "label": f"'{template_key}' layout preserves linear reading order"})
        else:
            fmt_points += 1.0
            fmt_checks.append({"ok": False, "label": "Two-column 'modern' template looks sharp, but 'executive' single-column parses most reliably in legacy ATS"})

        # PDF text extraction readiness
        if pdf_text_check is True or pdf_text_check is None:
            fmt_points += 2.0
            fmt_checks.append({"ok": True, "label": "Selectable vector text (no scanned images or icons blocking parsing)"})
        else:
            fmt_checks.append({"ok": False, "label": "PDF text extraction returned minimal text"})

        fmt_score = round(min(15.0, fmt_points), 1)
        fmt_expl = f"{sum(1 for c in fmt_checks if c['ok'])}/{len(fmt_checks)} ATS formatting checks passed."

        total_score = round(min(100.0, kw_score + skill_score + proj_score + exp_score + edu_score + fmt_score))
        label = (
            "Interview-Ready!"
            if total_score >= 80
            else ("Strong Draft" if total_score >= 60 else ("Getting Started" if total_score < 20 else "Ready to Polish"))
        )

        breakdown = [
            {"key": "jd_keyword_coverage", "label": "JD Keyword Coverage", "score": round(kw_score, 1), "max": 30, "explanation": kw_expl},
            {"key": "technical_skill_alignment", "label": "Technical Skill Alignment", "score": round(skill_score, 1), "max": 25, "explanation": skill_expl},
            {"key": "project_relevance", "label": "Project Relevance", "score": round(proj_score, 1), "max": 15, "explanation": proj_expl},
            {"key": "experience_relevance", "label": "Experience Relevance", "score": round(exp_score, 1), "max": 10, "explanation": exp_expl},
            {"key": "education_alignment", "label": "Education Alignment", "score": round(edu_score, 1), "max": 5, "explanation": edu_expl},
            {"key": "ats_formatting_quality", "label": "ATS Formatting Quality", "score": round(fmt_score, 1), "max": 15, "explanation": fmt_expl},
        ]

        action_items = [c["label"] for c in fmt_checks if not c["ok"]]
        if has_jd and match_report and match_report.get("missing_skills"):
            action_items.insert(0, f"Missing JD skills: {', '.join(match_report['missing_skills'][:5])}.")
        if exp_reqs:
            action_items.append(f"Check JD experience requirement: {exp_reqs[0]}")

        if use_ai:
            import json
            ai_data, ai_meta = generate_json(
                ATS_ANALYSIS_SYSTEM,
                build_ats_analysis_prompt(
                    json.dumps(breakdown),
                    json.dumps((match_report or {}).get("missing_skills", [])[:8]),
                ),
                validator=lambda d: isinstance(d.get("action_items"), list),
                endpoint="/api/ats/score",
            )
            if ai_data and ai_meta.get("used_ai"):
                items = [str(x).strip() for x in ai_data["action_items"] if str(x).strip()][:4]
                if items:
                    action_items = items

        return {
            "total_score": total_score,
            "label": label,
            "breakdown": breakdown,
            "formatting_checks": fmt_checks,
            "action_items": action_items[:6],
            "has_jd": has_jd,
            "disclaimer": "Internal heuristic compatibility estimate — not a guaranteed score from any commercial ATS vendor.",
        }
