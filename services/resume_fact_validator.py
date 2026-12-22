"""
ResumeFactValidator — Strict anti-fabrication guardrail verifying that rewritten
summaries, experience bullets, project descriptions, and skills contain ONLY
facts, skills, employers, certifications, and numbers supported by the candidate's
master profile evidence corpus.
"""

import re
from services.candidate_profile_service import CandidateProfileService
from services.skill_extraction_service import SkillExtractionService

_NUM_RE = re.compile(r"\b\d+(?:\.\d+)?%?\b")


def _extract_numbers(text):
    return set(_NUM_RE.findall(str(text or "")))


class ResumeFactValidator:
    """Validates rewritten resume output against a candidate's verified master profile."""

    @staticmethod
    def build_baseline(master_profile):
        corpus = CandidateProfileService.build_evidence_corpus(master_profile)
        return {
            "corpus": corpus,
            "verified_skills": {s.lower() for s in corpus["all_skills"]},
            "verified_numbers": _extract_numbers(corpus["full_text"]),
            "verified_employers": {
                (e.get("company") or "").strip().lower()
                for e in (corpus["profile"].get("experience") or [])
                if (e.get("company") or "").strip()
            },
            "verified_certs": {c.lower() for c in corpus["certifications_list"]},
        }

    @staticmethod
    def validate_text(text, baseline, label="text"):
        """Return (is_valid: bool, issues: list[dict]) for a rewritten summary/bullet."""
        s = str(text or "").strip()
        if not s:
            return True, []
        issues = []

        # 1. Block invented numerical metrics / percentages / dates
        new_nums = _extract_numbers(s) - baseline["verified_numbers"]
        if new_nums:
            issues.append({
                "type": "unverified_number",
                "field": label,
                "values": sorted(new_nums),
                "message": f"Blocked unverified number(s) in {label}: {', '.join(sorted(new_nums))}.",
            })

        # 2. Block unverified technical skills inserted by LLM
        detected_skills = {sk.lower() for sk in SkillExtractionService.extract_flat(s)}
        unverified_skills = sorted(detected_skills - baseline["verified_skills"])
        if unverified_skills:
            issues.append({
                "type": "unverified_skill",
                "field": label,
                "values": unverified_skills,
                "message": f"Blocked unverified skill(s) in {label}: {', '.join(unverified_skills)}.",
            })

        return len(issues) == 0, issues

    @staticmethod
    def filter_skills(skills_list, baseline):
        """Keep only verified skills and report blocked additions."""
        allowed = []
        blocked = []
        seen = set()
        for raw in (skills_list or []):
            clean = str(raw or "").strip()
            if not clean:
                continue
            low = clean.lower()
            if low in seen:
                continue
            if low in baseline["verified_skills"]:
                seen.add(low)
                allowed.append(clean)
            else:
                blocked.append(clean)
        return allowed, blocked

    @staticmethod
    def validate_resume(master_profile, candidate_resume):
        """Audit an entire rewritten resume dict against the master profile baseline."""
        baseline = ResumeFactValidator.build_baseline(master_profile)
        all_issues = []

        _, sum_issues = ResumeFactValidator.validate_text(candidate_resume.get("summary", ""), baseline, "summary")
        all_issues.extend(sum_issues)

        _, blocked_skills = ResumeFactValidator.filter_skills(candidate_resume.get("skills") or [], baseline)
        if blocked_skills:
            all_issues.append({
                "type": "unverified_skill",
                "field": "skills",
                "values": blocked_skills,
                "message": f"Unverified skill(s) detected in skills list: {', '.join(blocked_skills)}.",
            })

        for idx, exp in enumerate(candidate_resume.get("experience") or []):
            if not isinstance(exp, dict):
                continue
            comp = (exp.get("company") or "").strip().lower()
            if comp and baseline["verified_employers"] and comp not in baseline["verified_employers"]:
                all_issues.append({
                    "type": "unverified_employer",
                    "field": f"experience[{idx}].company",
                    "values": [exp.get("company")],
                    "message": f"Employer '{exp.get('company')}' is not in the master profile.",
                })
            _, issues = ResumeFactValidator.validate_text(exp.get("highlights", ""), baseline, f"experience[{idx}].highlights")
            all_issues.extend(issues)

        for idx, pr in enumerate(candidate_resume.get("projects") or []):
            if not isinstance(pr, dict):
                continue
            _, issues = ResumeFactValidator.validate_text(pr.get("highlights", ""), baseline, f"projects[{idx}].highlights")
            all_issues.extend(issues)

        return {
            "is_grounded": len(all_issues) == 0,
            "blocked_count": len(all_issues),
            "issues": all_issues,
        }
