"""
ResumeRewriterService — Section-level resume optimization grounded strictly in
the candidate's verified master profile and validated by ResumeFactValidator.
Supports:
- rewrite_summary
- rewrite_experience
- optimize_projects
- optimize_skills (categorized into languages, frameworks, tools, soft skills)
"""

import json
import re
from datetime import datetime, timezone

from db import get_connection, init_db
from services.ai_provider_service import AIProviderService
from services.candidate_profile_service import CandidateProfileService
from services.jd_parsing_service import JDParsingService
from services.prompts import (
    PROJECT_OPTIMIZATION_SYSTEM,
    SUMMARY_GENERATION_SYSTEM,
    build_project_optimization_prompt,
    build_summary_prompt,
)
from services.resume_fact_validator import ResumeFactValidator
from services.resume_optimization_service import _strengthen_bullets, _relevance_score
from services.skill_extraction_service import SkillExtractionService
from services.skill_matching_service import SkillMatchingService

_LANG_KEYS = {"python", "java", "c++", "c", "c#", "javascript", "typescript", "go", "rust", "sql", "r", "kotlin", "swift", "php", "ruby", "scala", "html", "css"}
_FRAMEWORK_KEYS = {"react", "next.js", "vue", "angular", "flask", "fastapi", "django", "node.js", "express", "spring boot", "pytorch", "tensorflow", "langchain", "scikit-learn", "opencv", "pandas", "numpy", "flutter", "tailwind"}
_TOOL_KEYS = {"docker", "kubernetes", "git", "github", "aws", "gcp", "azure", "postgresql", "mysql", "mongodb", "redis", "sqlite", "apache kafka", "kafka", "jenkins", "terraform", "linux", "ci/cd", "rest api", "graphql", "vercel", "postman", "excel", "power bi", "tableau"}


def _log_optimization(user_id, resume_version_id, jd_id, section, before_obj, after_obj, mode, blocked_count):
    try:
        init_db()
        now = datetime.now(timezone.utc).isoformat()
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
                    int(user_id) if user_id else None,
                    int(resume_version_id) if resume_version_id else None,
                    int(jd_id) if jd_id else None,
                    str(section)[:40],
                    json.dumps(before_obj),
                    json.dumps(after_obj),
                    str(mode)[:40],
                    int(blocked_count or 0),
                    now,
                ),
            )
            conn.commit()
    except Exception:
        pass


class ResumeRewriterService:
    """Section-level factual resume rewriter backed by ResumeFactValidator."""

    @staticmethod
    def rewrite_summary(profile, jd_text="", target_role="", user_id=None, resume_version_id=None, jd_id=None):
        p = CandidateProfileService.normalize_profile(profile)
        baseline = ResumeFactValidator.build_baseline(p)
        parsed_jd = JDParsingService.parse(jd_text or "", use_ai=False) if jd_text else {"job_title": target_role}
        match = SkillMatchingService.match(p, parsed_jd) if jd_text else {"exact_matches": p["skills"][:5]}
        role = (target_role or parsed_jd.get("job_title") or p.get("title") or "Software Engineer").strip()
        matched_skills = (match.get("exact_matches") or p["skills"][:5])[:6]

        before_summary = p.get("summary", "")
        # Grounded deterministic rewrite
        if before_summary:
            polished = before_summary.strip()
            if role and role.lower() not in polished.lower() and len(polished.split()) < 65:
                sk_str = f" with hands-on strength in {', '.join(matched_skills[:4])}" if matched_skills else ""
                after_summary = f"{role}{sk_str}. {polished}"
            else:
                after_summary = polished
        else:
            sk_str = ", ".join(matched_skills[:5]) or "software development"
            after_summary = f"{role} with verified skills in {sk_str}. Focused on reliable engineering, clean architecture, and practical delivery."

        mode = "deterministic"
        blocked = []
        if AIProviderService.status()["configured"]:
            ai_data, meta = AIProviderService.complete_json(
                SUMMARY_GENERATION_SYSTEM,
                build_summary_prompt(before_summary, role, json.dumps(matched_skills), len(p["experience"])),
                validator=lambda d: isinstance(d.get("summary"), str) and len(d["summary"].strip()) >= 15,
                user_id=user_id,
                endpoint="/api/ai/rewrite-summary",
            )
            if ai_data and meta.get("used_ai"):
                cand_sum = ai_data["summary"].strip()
                ok, issues = ResumeFactValidator.validate_text(cand_sum, baseline, "summary")
                if ok:
                    after_summary = cand_sum
                    mode = f"ai:{meta['provider']}"
                else:
                    blocked.extend(issues)

        _log_optimization(user_id, resume_version_id, jd_id, "summary", {"summary": before_summary}, {"summary": after_summary}, mode, len(blocked))
        return {
            "before": before_summary,
            "after": after_summary,
            "matched_skills_used": matched_skills,
            "mode": mode,
            "blocked_issues": blocked,
        }

    @staticmethod
    def rewrite_experience(profile, jd_text="", user_id=None, resume_version_id=None, jd_id=None):
        p = CandidateProfileService.normalize_profile(profile)
        baseline = ResumeFactValidator.build_baseline(p)
        parsed_jd = JDParsingService.parse(jd_text or "", use_ai=False) if jd_text else {}
        kws = {k.lower() for k in (parsed_jd.get("ats_keywords") or []) + (parsed_jd.get("technical_skills") or [])}

        before = p["experience"]
        after = []
        for e in before:
            after.append({
                "role": e.get("role", ""),
                "company": e.get("company", ""),
                "location": e.get("location", ""),
                "dates": e.get("dates", ""),
                "highlights": _strengthen_bullets(e.get("highlights", "")),
            })
        if kws:
            after.sort(key=lambda e: _relevance_score(f"{e['role']} {e['highlights']}", kws), reverse=True)

        mode = "deterministic"
        blocked = []
        if AIProviderService.status()["configured"] and after:
            ai_data, meta = AIProviderService.complete_json(
                PROJECT_OPTIMIZATION_SYSTEM,
                "Tighten each experience entry's highlights with strong action verbs and zero fabricated facts/metrics. "
                "Return JSON: {\"experience\": [{\"role\",\"company\",\"location\",\"dates\",\"highlights\"}]}.\n"
                f"TARGET_KEYWORDS: {json.dumps(sorted(kws)[:20])}\n"
                f"VERIFIED_EXPERIENCE: {json.dumps(after)}",
                validator=lambda d: isinstance(d.get("experience"), list),
                user_id=user_id,
                endpoint="/api/ai/rewrite-experience",
            )
            if ai_data and meta.get("used_ai") and len(ai_data["experience"]) == len(after):
                any_accepted = False
                for idx, item in enumerate(ai_data["experience"]):
                    if not isinstance(item, dict):
                        continue
                    hl = str(item.get("highlights") or "").strip()
                    if not hl:
                        continue
                    ok, issues = ResumeFactValidator.validate_text(hl, baseline, f"experience[{idx}].highlights")
                    if ok:
                        after[idx]["highlights"] = _strengthen_bullets(hl)
                        any_accepted = True
                    else:
                        blocked.extend(issues)
                if any_accepted:
                    mode = f"ai:{meta['provider']}"

        _log_optimization(user_id, resume_version_id, jd_id, "experience", before, after, mode, len(blocked))
        return {"before": before, "after": after, "mode": mode, "blocked_issues": blocked}

    @staticmethod
    def optimize_projects(profile, jd_text="", target_role="", user_id=None, resume_version_id=None, jd_id=None):
        p = CandidateProfileService.normalize_profile(profile)
        baseline = ResumeFactValidator.build_baseline(p)
        parsed_jd = JDParsingService.parse(jd_text or "", use_ai=False) if jd_text else {}
        kws = {k.lower() for k in (parsed_jd.get("ats_keywords") or []) + (parsed_jd.get("technical_skills") or [])}
        role = target_role or parsed_jd.get("job_title") or p.get("title") or ""

        before = p["projects"]
        after = []
        for pr in before:
            after.append({
                "name": pr.get("name", ""),
                "tech": pr.get("tech", ""),
                "link": pr.get("link", ""),
                "highlights": _strengthen_bullets(pr.get("highlights", "")),
                "_rel": _relevance_score(f"{pr.get('name','')} {pr.get('tech','')} {pr.get('highlights','')}", kws),
            })
        after.sort(key=lambda x: x["_rel"], reverse=True)
        for pr in after:
            pr.pop("_rel", None)

        mode = "deterministic"
        blocked = []
        if AIProviderService.status()["configured"] and after:
            ai_data, meta = AIProviderService.complete_json(
                PROJECT_OPTIMIZATION_SYSTEM,
                build_project_optimization_prompt(json.dumps(after), role, json.dumps(sorted(kws)[:20])),
                validator=lambda d: isinstance(d.get("projects"), list),
                user_id=user_id,
                endpoint="/api/ai/optimize-projects",
            )
            if ai_data and meta.get("used_ai") and len(ai_data["projects"]) == len(after):
                any_accepted = False
                for idx, item in enumerate(ai_data["projects"]):
                    if not isinstance(item, dict):
                        continue
                    hl = str(item.get("highlights") or "").strip()
                    if not hl:
                        continue
                    ok, issues = ResumeFactValidator.validate_text(hl, baseline, f"projects[{idx}].highlights")
                    if ok:
                        after[idx]["highlights"] = _strengthen_bullets(hl)
                        any_accepted = True
                    else:
                        blocked.extend(issues)
                if any_accepted:
                    mode = f"ai:{meta['provider']}"

        _log_optimization(user_id, resume_version_id, jd_id, "projects", before, after, mode, len(blocked))
        return {"before": before, "after": after, "mode": mode, "blocked_issues": blocked}

    @staticmethod
    def optimize_skills(profile, jd_text="", user_id=None, resume_version_id=None, jd_id=None):
        p = CandidateProfileService.normalize_profile(profile)
        parsed_jd = JDParsingService.parse(jd_text or "", use_ai=False) if jd_text else {}
        match = SkillMatchingService.match(p, parsed_jd) if jd_text else {"exact_matches": [], "semantic_matches": [], "missing_skills": []}

        exact_low = {s.lower() for s in match.get("exact_matches") or []}
        sem_low = {m["candidate_skill"].lower() for m in match.get("semantic_matches") or []}
        prioritized = sorted(
            p["skills"],
            key=lambda s: (0 if s.lower() in exact_low else (1 if s.lower() in sem_low else 2)),
        )

        categorized = {
            "programming_languages": [],
            "frameworks_libraries": [],
            "databases_and_tools": [],
            "soft_and_other": [],
        }
        for s in prioritized:
            low = s.lower()
            if low in _LANG_KEYS:
                categorized["programming_languages"].append(s)
            elif low in _FRAMEWORK_KEYS:
                categorized["frameworks_libraries"].append(s)
            elif low in _TOOL_KEYS:
                categorized["databases_and_tools"].append(s)
            else:
                categorized["soft_and_other"].append(s)

        _log_optimization(user_id, resume_version_id, jd_id, "skills", p["skills"], prioritized, "deterministic", 0)
        return {
            "before": p["skills"],
            "prioritized_skills": prioritized,
            "categorized": categorized,
            "matched_skills": match.get("exact_matches") or [],
            "missing_skills": match.get("missing_skills") or [],
            "mode": "deterministic",
            "note": "Reordered and categorized verified skills only — zero missing JD skills were added.",
        }
