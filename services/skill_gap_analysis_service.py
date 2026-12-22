"""
SkillGapAnalysisService — Produces prioritized, transparent gap analysis
and upskilling/clarification recommendations grounded strictly in profile evidence.
"""

from services.ai_client import generate_json
from services.prompts import SKILL_GAP_ANALYSIS_SYSTEM, build_skill_gap_prompt


class SkillGapAnalysisService:
    """Turns a SkillMatchingService report into actionable prioritized guidance."""

    @staticmethod
    def analyze(parsed_jd, match_report, use_ai=True):
        missing = match_report.get("missing_skills") or []
        semantic = match_report.get("semantic_matches") or []
        exact = match_report.get("exact_matches") or []
        verified = match_report.get("verified_experience") or []
        preferred = match_report.get("preferred_skills") or []

        mandatory_lower = {s.lower() for s in (parsed_jd.get("mandatory_skills") or [])}
        critical_gaps = [s for s in missing if s.lower() in mandatory_lower]
        other_gaps = [s for s in missing if s.lower() not in mandatory_lower]
        missing_preferred = [p["skill"] for p in preferred if p.get("status") != "exact"]

        unverified_exact = [s for s in exact if s not in verified]

        recommendations = []
        if critical_gaps:
            recommendations.append(
                f"Critical mandatory gaps: {', '.join(critical_gaps[:5])}. Only add them after gaining hands-on proof — never claim unverified skills."
            )
        if semantic:
            pairs = ", ".join(f"{m['candidate_skill']} → {m['jd_skill']}" for m in semantic[:4])
            recommendations.append(
                f"Transferable/related skills found ({pairs}). Emphasize adjacent experience honestly without claiming exact equivalence."
            )
        if unverified_exact:
            recommendations.append(
                f"Back these listed skills with concrete project or work bullets: {', '.join(unverified_exact[:5])}."
            )
        if missing_preferred:
            recommendations.append(
                f"Optional nice-to-have skills to differentiate your application: {', '.join(missing_preferred[:4])}."
            )
        if not missing and exact:
            recommendations.append(
                "Strong coverage! Focus on quantifying real outcomes in your top experience and project bullets."
            )

        mode = "deterministic"
        if use_ai and (critical_gaps or other_gaps or semantic):
            ai_data, ai_meta = generate_json(
                SKILL_GAP_ANALYSIS_SYSTEM,
                build_skill_gap_prompt(
                    parsed_jd.get("job_title", "Target Role"),
                    critical_gaps or other_gaps[:6],
                    missing_preferred[:5],
                    semantic[:5],
                ),
                validator=lambda d: isinstance(d.get("recommendations"), list),
                endpoint="/api/jd/skill-gap",
            )
            if ai_data and ai_meta.get("used_ai"):
                ai_recs = [str(r).strip() for r in ai_data["recommendations"] if str(r).strip()][:5]
                if ai_recs:
                    recommendations = ai_recs
                    mode = f"ai:{ai_meta.get('provider')}"

        return {
            "critical_gaps": critical_gaps,
            "secondary_gaps": other_gaps,
            "missing_preferred": missing_preferred,
            "unverified_listed_skills": unverified_exact,
            "verified_strengths": verified,
            "recommendations": recommendations,
            "mode": mode,
        }
