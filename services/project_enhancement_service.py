"""
ProjectEnhancementService — Module 3: AI Project Description Enhancer.
Polishes project details strictly from candidate-provided facts. Never invents
implementation details, technologies, or numerical metrics.
"""

from services.skill_extraction_service import SkillExtractionService, parse_skills_list
from services.jd_parsing_service import JDParsingService
from services.resume_optimization_service import _strengthen_bullets


class ProjectEnhancementService:
    """Transforms structured project inputs into crisp, ATS-ready copy."""

    @staticmethod
    def enhance(payload):
        p = payload or {}
        name = str(p.get("name") or "").strip()
        objective = str(p.get("objective") or "").strip()
        tech_list = parse_skills_list(p.get("technologies") or p.get("tech") or "")
        implementation = str(p.get("implementation") or "").strip()
        contribution = str(p.get("contribution") or "").strip()
        challenges = str(p.get("challenges") or "").strip()
        results = str(p.get("results") or "").strip()
        github_link = str(p.get("github_link") or "").strip()
        demo_link = str(p.get("demo_link") or "").strip()
        jd_text = str(p.get("job_description") or "").strip()

        if not name:
            raise ValueError("Project name is required.")

        tech_str = ", ".join(tech_list)
        summary_parts = []
        if objective:
            summary_parts.append(objective.rstrip(".") + ".")
        if tech_str:
            summary_parts.append(f"Built with {tech_str}.")
        summary = " ".join(summary_parts) or f"{name} engineering project."

        raw_bullets = []
        if implementation:
            raw_bullets.append(implementation)
        if contribution:
            raw_bullets.append(contribution)
        if challenges:
            raw_bullets.append(f"Resolved key engineering challenge: {challenges}")
        if results:
            raw_bullets.append(f"Outcome: {results}")
        if not raw_bullets and objective:
            raw_bullets.append(f"Designed and implemented {name} to address: {objective}")

        polished_bullets = [ln for ln in _strengthen_bullets("\n".join(raw_bullets)).splitlines() if ln.strip()]

        # Match verified project technologies against optional JD keywords (never adds missing skills!)
        matched_jd_keywords = []
        if jd_text:
            parsed_jd = JDParsingService.parse(jd_text, use_ai=False)
            proj_skills = {s.lower() for s in tech_list + SkillExtractionService.extract_flat(" ".join(raw_bullets))}
            matched_jd_keywords = [k for k in parsed_jd.get("ats_keywords", []) if k.lower() in proj_skills]

        return {
            "professional_title": f"{name} — {tech_list[0]} Project" if tech_list else name,
            "summary": summary,
            "technical_details": implementation or objective,
            "bullets": polished_bullets,
            "tech_stack": tech_list,
            "matched_jd_keywords": matched_jd_keywords,
            "links": {"github": github_link, "demo": demo_link},
            "factuality_note": "Generated strictly from your supplied inputs — no technologies or metrics were fabricated.",
        }
