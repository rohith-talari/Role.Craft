"""
JDCompatibilityService — Independent JD Match Score (total = 100%):
- Required skill alignment:       30%
- JD keyword coverage:            20%
- Project relevance:              20%
- Experience alignment:           15%
- Education alignment:             5%
- Role & responsibility alignment:10%

Never treats a missing keyword as proof that the candidate lacks the underlying skill.
"""

import re
from services.skill_matching_service import SkillMatchingService
from services.keyword_analysis_service import KeywordAnalysisService

RESP_STOPWORDS = {
    "build", "work", "team", "teams", "using", "with", "that", "from", "have",
    "will", "strong", "across", "other", "good", "high", "skills", "experience",
    "ability", "role", "help", "make", "code", "data", "system", "systems",
}


def _tokenize_meaningful(text):
    return {w for w in re.findall(r"\b[a-z]{4,}\b", (text or "").lower()) if w not in RESP_STOPWORDS}


class JDCompatibilityService:
    """Computes an independent, transparent JD Compatibility Score."""

    WEIGHTS = {
        "required_skill_alignment": 30,
        "jd_keyword_coverage": 20,
        "project_relevance": 20,
        "experience_alignment": 15,
        "education_alignment": 5,
        "responsibility_alignment": 10,
    }

    @staticmethod
    def evaluate(parsed_resume, parsed_jd):
        raw_text = parsed_resume.get("raw_text") or ""
        sections = parsed_resume.get("sections") or {}

        # Reuse existing SkillMatchingService via synthetic profile built from parsed resume
        synthetic_profile = {
            "title": parsed_resume.get("contact", {}).get("name", ""),
            "summary": sections.get("summary", ""),
            "skills": parsed_resume.get("skills", []),
            "experience": [{"highlights": sections.get("experience", "")}] if sections.get("experience") else [],
            "projects": [{"highlights": sections.get("projects", "")}] if sections.get("projects") else [],
            "education": [{"degree": sections.get("education", "")}] if sections.get("education") else [],
            "certifications": sections.get("certifications", ""),
        }
        match = SkillMatchingService.match(synthetic_profile, parsed_jd)
        kw_report = KeywordAnalysisService.analyze(raw_text, parsed_jd.get("ats_keywords") or [])

        # 1. Required skill alignment (30%) & general domain fallback for non-tech JDs
        jd_domain_tokens = _tokenize_meaningful(
            " ".join([
                parsed_jd.get("job_title", ""),
                " ".join(parsed_jd.get("responsibilities") or []),
                " ".join(parsed_jd.get("mandatory_qualifications") or []),
            ])
        )
        resume_tokens = _tokenize_meaningful(raw_text)
        domain_overlap = (
            len(jd_domain_tokens.intersection(resume_tokens)) / len(jd_domain_tokens)
            if jd_domain_tokens else 0.0
        )

        tot_req = max(1, match["total_required"])
        if match["total_required"] > 0:
            skill_ratio = min(1.0, (len(match["exact_matches"]) + 0.35 * len(match["semantic_matches"])) / tot_req)
        else:
            skill_ratio = min(1.0, domain_overlap * 1.3)
        s_skills = round(skill_ratio * 30, 1)

        # 2. JD keyword coverage (20%)
        cov_pct = kw_report["coverage_pct"]
        if cov_pct is not None and kw_report["total_jd_keywords"] > 0:
            s_keywords = round((cov_pct / 100.0) * 20, 1)
        else:
            s_keywords = round(min(1.0, domain_overlap * 1.3) * 20, 1)

        # 3. Project relevance (20%)
        proj_text = sections.get("projects", "")
        jd_tech = parsed_jd.get("technical_skills") or []
        relevant_projects = []
        if proj_text:
            if jd_tech:
                proj_kw_hits = [k for k in jd_tech if re.search(rf"(?<![a-z0-9]){re.escape(k.lower())}(?![a-z0-9])", proj_text.lower())]
                proj_ratio = min(1.0, len(proj_kw_hits) / max(1, min(6, len(jd_tech))))
                s_projects = round(min(1.0, 0.25 + 0.75 * proj_ratio) * 20, 1) if proj_kw_hits else round(0.1 * 20, 1)
                for ln in proj_text.splitlines():
                    if any(k.lower() in ln.lower() for k in proj_kw_hits[:6]) and 5 <= len(ln.strip()) <= 140:
                        relevant_projects.append(ln.strip().lstrip("•-* "))
            else:
                p_overlap = len(jd_domain_tokens.intersection(_tokenize_meaningful(proj_text))) / max(1, len(jd_domain_tokens))
                s_projects = round(min(1.0, p_overlap * 1.5) * 20, 1)
        else:
            s_projects = 0.0

        # 4. Experience alignment (15%)
        exp_text = sections.get("experience", "")
        if exp_text:
            if jd_tech:
                exp_hits = [k for k in jd_tech if re.search(rf"(?<![a-z0-9]){re.escape(k.lower())}(?![a-z0-9])", exp_text.lower())]
                exp_ratio = min(1.0, len(exp_hits) / max(1, min(6, len(jd_tech))))
                s_exp = round(min(1.0, 0.25 + 0.75 * exp_ratio) * 15, 1) if exp_hits else round(0.1 * 15, 1)
            else:
                e_overlap = len(jd_domain_tokens.intersection(_tokenize_meaningful(exp_text))) / max(1, len(jd_domain_tokens))
                s_exp = round(min(1.0, e_overlap * 1.5) * 15, 1)
        else:
            s_exp = 0.0

        # 5. Education alignment (5%)
        edu_text = sections.get("education", "").lower()
        edu_reqs = parsed_jd.get("educational_requirements") or []
        if not edu_text:
            s_edu = 0.0
        elif edu_reqs:
            matched_edu = any(
                w in edu_text for w in ("b.tech", "b.e", "bachelor", "b.sc", "m.tech", "master", "m.sc", "mba", "phd", "computer science", "information technology", "engineering")
            )
            s_edu = 5.0 if matched_edu else 3.0
        else:
            s_edu = 5.0

        # 6. Role & responsibility alignment (10%)
        resp_text = " ".join(parsed_jd.get("responsibilities") or []) + " " + (parsed_jd.get("job_title") or "")
        resp_tokens = _tokenize_meaningful(resp_text)
        res_tokens = _tokenize_meaningful(raw_text)
        if resp_tokens:
            overlap_ratio = len(resp_tokens.intersection(res_tokens)) / max(1, min(18, len(resp_tokens)))
            s_resp = round(min(1.0, overlap_ratio * 1.4) * 10, 1)
        else:
            s_resp = 6.0 if sections.get("summary") else 3.0

        # Weak sections diagnostics
        weak_sections = []
        if not sections.get("summary"):
            weak_sections.append("Summary: Missing professional summary tailored to the target role.")
        elif jd_tech and not any(k.lower() in sections["summary"].lower() for k in jd_tech[:6]):
            weak_sections.append("Summary: Present, but lacks key terms from the target JD.")
        if not proj_text:
            weak_sections.append("Projects: No dedicated Projects section detected.")
        elif s_projects < 12:
            weak_sections.append("Projects: Limited overlap with the JD's core technical stack.")
        if not exp_text:
            weak_sections.append("Experience: No dedicated Experience/Internship section detected.")
        elif s_exp < 9:
            weak_sections.append("Experience: Few JD technologies reflected inside work bullets.")
        if not edu_text:
            weak_sections.append("Education: Education section not clearly detected.")

        total_score = round(min(100.0, s_skills + s_keywords + s_projects + s_exp + s_edu + s_resp))
        label = "Strong Match" if total_score >= 78 else ("Partial Match" if total_score >= 50 else "Low Match")

        breakdown = [
            {"key": "required_skill_alignment", "label": "Required Skill Alignment", "score": s_skills, "max": 30, "explanation": f"{len(match['exact_matches'])} exact, {len(match['semantic_matches'])} related out of {match['total_required']} required JD skills."},
            {"key": "jd_keyword_coverage", "label": "JD Keyword Coverage", "score": s_keywords, "max": 20, "explanation": f"{len(kw_report['matched_keywords'])}/{kw_report['total_jd_keywords']} important JD keywords detected in resume text."},
            {"key": "project_relevance", "label": "Project Relevance", "score": s_projects, "max": 20, "explanation": "Measures overlap between Projects section and JD technical requirements." if proj_text else "No Projects section found."},
            {"key": "experience_alignment", "label": "Experience Alignment", "score": s_exp, "max": 15, "explanation": "Measures alignment between Experience bullets and JD stack." if exp_text else "No Experience section found."},
            {"key": "education_alignment", "label": "Education Alignment", "score": s_edu, "max": 5, "explanation": "Checks degree/field alignment against JD requirements."},
            {"key": "responsibility_alignment", "label": "Role & Responsibility Alignment", "score": s_resp, "max": 10, "explanation": "Token overlap between JD responsibilities/title and resume body."},
        ]

        return {
            "score": total_score,
            "label": label,
            "breakdown": breakdown,
            "matched_skills": match["exact_matches"],
            "semantic_matches": match["semantic_matches"],
            "missing_skills": match["missing_skills"],
            "preferred_skills": match["preferred_skills"],
            "verified_experience": match["verified_experience"],
            "important_keywords": parsed_jd.get("ats_keywords") or [],
            "relevant_projects": relevant_projects[:5],
            "weak_sections": weak_sections,
            "keyword_report": kw_report,
            "disclaimer": "Missing keywords only indicate text was not detected in the resume — never proof that the candidate lacks the underlying skill.",
        }
