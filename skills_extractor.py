"""
Backward-compatible wrapper delegating to the modular services layer.
Avoids duplicating skill taxonomies or scoring logic across modules.
"""

from datetime import datetime
import re

from services.skill_extraction_service import SkillExtractionService, parse_skills_list
from services.candidate_profile_service import CandidateProfileService
from services.jd_parsing_service import JDParsingService
from services.skill_matching_service import SkillMatchingService
from services.ats_scoring_service import ATSScoringService

ACTION_VERBS = {
    "architected", "automated", "built", "created", "delivered", "designed",
    "developed", "drove", "engineered", "executed", "grew", "implemented",
    "improved", "increased", "launched", "led", "managed", "mentored",
    "migrated", "optimized", "orchestrated", "pioneered", "reduced",
    "refactored", "resolved", "scaled", "shipped", "simplified", "spearheaded",
    "streamlined", "transformed",
}

ROLE_PROFILES = [
    ("Full-Stack Developer", {"JavaScript", "TypeScript", "React", "Node.js", "Python", "Flask", "Django", "SQL", "PostgreSQL", "HTML", "CSS"}),
    ("Backend Engineer", {"Python", "Flask", "Django", "FastAPI", "Node.js", "Java", "Spring Boot", "Go", "PostgreSQL", "MongoDB", "REST API", "Docker", "Microservices"}),
    ("Frontend Engineer", {"JavaScript", "TypeScript", "React", "Next.js", "Vue.js", "Angular", "Tailwind CSS", "CSS", "HTML", "Accessibility", "Redux", "Vite"}),
    ("Data Scientist / ML Engineer", {"Python", "Machine Learning", "Deep Learning", "TensorFlow", "PyTorch", "Pandas", "NumPy", "Scikit-learn", "NLP", "SQL", "Data Analysis", "LLM"}),
    ("Data Analyst", {"SQL", "Python", "Excel", "Power BI", "Tableau", "Data Analysis", "Data Visualization", "Statistics", "R"}),
    ("DevOps / Cloud Engineer", {"AWS", "GCP", "Azure", "Docker", "Kubernetes", "Terraform", "CI/CD", "GitHub Actions", "Linux", "Nginx", "Python", "Bash"}),
    ("Product / Project Manager", {"Product Management", "Project Management", "Agile", "Scrum", "Jira", "Stakeholder Management", "Strategic Planning", "Communication", "Leadership"}),
]


def extract_skills(resume_text):
    return set(SkillExtractionService.extract_flat(resume_text))


def categorize_skills(skills):
    return SkillExtractionService.categorize_for_display(skills)


def extract_experience_years(resume_text):
    if not resume_text:
        return 0
    text = str(resume_text).lower()
    explicit = [int(y) for y in re.findall(r"\b(\d{1,2})\s*\+?\s*years?\b", text) if int(y) <= 45]
    best = max(explicit) if explicit else 0

    current_year = datetime.now().year
    ranges = re.findall(r"\b(19\d{2}|20\d{2})\s*(?:[-–—]|to)\s*(19\d{2}|20\d{2}|present|current|now)\b", text)
    intervals = []
    for start_s, end_s in ranges:
        start = int(start_s)
        end = current_year if end_s in {"present", "current", "now"} else int(end_s)
        if 1970 <= start <= current_year and start <= end <= current_year + 1:
            intervals.append((start, end))

    total_span = 0
    if intervals:
        intervals.sort()
        merged = [list(intervals[0])]
        for s, e in intervals[1:]:
            if s <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        total_span = sum(max(0, e - s) for s, e in merged)
    return max(best, total_span)


def suggest_roles(skills, current_title=""):
    skill_lower = {s.lower() for s in skills}
    scored = []
    for role, target_set in ROLE_PROFILES:
        overlap = len({t.lower() for t in target_set}.intersection(skill_lower))
        if overlap > 0:
            pct = min(99, round((overlap / min(6, len(target_set))) * 100))
            scored.append({"role": role, "score": pct, "matched_count": overlap})
    scored.sort(key=lambda r: (r["score"], r["matched_count"]), reverse=True)
    if not scored and current_title:
        scored.append({"role": current_title.strip(), "score": 70, "matched_count": 1})
    return scored[:4]


def analyze_resume(data, experience_items=None, education_items=None, project_items=None, job_description=""):
    """Unified analyzer returning live ATS heuristic, skill match, and JD summary."""
    profile_input = dict(data or {})
    if experience_items is not None:
        profile_input["experience"] = experience_items
    if education_items is not None:
        profile_input["education"] = education_items
    if project_items is not None:
        profile_input["projects"] = project_items

    corpus = CandidateProfileService.build_evidence_corpus(profile_input)
    p = corpus["profile"]
    all_skills = corpus["all_skills"]
    experience_years = extract_experience_years(corpus["full_text"])

    impact_text = f"{p['summary']}\n{corpus['experience_text']}\n{corpus['project_text']}"
    metric_hits = re.findall(
        r"\b\d+(?:\.\d+)?\s*(?:%|\+|x|k|m|b|ms|hrs?|hours?|days?|users?|clients?|projects?|engineers?)\b|\$\d[\d,.]*",
        impact_text,
        re.IGNORECASE,
    )
    words = set(re.findall(r"\b[a-z]+\b", impact_text.lower()))
    verbs_used = sorted(words.intersection(ACTION_VERBS))

    jd_text = (job_description or (data or {}).get("job_description") or "").strip()
    parsed_jd = JDParsingService.parse(jd_text, use_ai=False) if len(jd_text) >= 20 else None
    match_report = SkillMatchingService.match(p, parsed_jd) if parsed_jd else None
    ats_report = ATSScoringService.evaluate(
        p,
        parsed_jd=parsed_jd,
        match_report=match_report,
        template_key=p.get("template", "neubrutalist"),
        use_ai=False,
    )

    tips = [{"ok": c["ok"], "text": c["label"]} for c in ats_report["formatting_checks"]]
    if len(metric_hits) >= 2:
        tips.append({"ok": True, "text": f"Great impact! Found {len(metric_hits)} quantified metrics."})
    else:
        tips.append({"ok": False, "text": "Quantify achievements with numbers (%, $, latency, users)."})

    jd_match = None
    if match_report:
        matched = match_report["exact_matches"]
        missing = match_report["missing_skills"]
        jd_match = {
            "total": match_report["total_required"],
            "percentage": match_report["match_percentage"],
            "exact_match_pct": match_report["exact_match_pct"],
            "matched": matched,
            "semantic": match_report["semantic_matches"],
            "missing": missing,
            "verified_experience": match_report["verified_experience"],
        }

    return {
        "score": ats_report["total_score"],
        "label": ats_report["label"],
        "skills": all_skills,
        "categorized_skills": categorize_skills(all_skills),
        "experience_years": experience_years,
        "metrics_count": len(metric_hits),
        "action_verbs": verbs_used[:8],
        "tips": tips,
        "jd_match": jd_match,
        "ats_report": ats_report,
        "role_suggestions": suggest_roles(all_skills, p.get("title", "")),
    }


__all__ = [
    "extract_skills",
    "parse_skills_list",
    "categorize_skills",
    "extract_experience_years",
    "suggest_roles",
    "analyze_resume",
]
