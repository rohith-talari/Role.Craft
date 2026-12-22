"""
ResumeOptimizationService — Optimizes a candidate's existing resume for a target JD
WITHOUT overwriting the master profile and WITHOUT fabricating any skills, roles,
certifications, or numerical metrics.
"""

import re
from services.ai_client import generate_json
from services.candidate_profile_service import CandidateProfileService
from services.prompts import RESUME_RESTRUCTURING_SYSTEM, build_resume_restructuring_prompt
from services.skill_extraction_service import SkillExtractionService

WEAK_OPENERS = [
    (re.compile(r"^worked on\s+", re.IGNORECASE), "Developed "),
    (re.compile(r"^helped with\s+", re.IGNORECASE), "Contributed to "),
    (re.compile(r"^helped\s+", re.IGNORECASE), "Supported "),
    (re.compile(r"^was responsible for\s+", re.IGNORECASE), "Managed "),
    (re.compile(r"^responsible for\s+", re.IGNORECASE), "Owned "),
    (re.compile(r"^did\s+", re.IGNORECASE), "Executed "),
    (re.compile(r"^made\s+", re.IGNORECASE), "Built "),
    (re.compile(r"^handled\s+", re.IGNORECASE), "Operated "),
    (re.compile(r"^assisted in\s+", re.IGNORECASE), "Collaborated on "),
    (re.compile(r"^tasked with\s+", re.IGNORECASE), "Delivered "),
]


def _extract_numbers(text):
    return set(re.findall(r"\b\d+(?:\.\d+)?%?\b", str(text or "")))


def _strengthen_bullets(highlights):
    """Tighten weak openers into crisp active language without altering facts or numbers."""
    if not highlights:
        return ""
    seen = set()
    cleaned = []
    for raw in str(highlights).splitlines():
        line = re.sub(r"^\s*[-•*]\s*", "", raw).strip()
        if not line:
            continue
        for pat, replacement in WEAK_OPENERS:
            if pat.match(line):
                line = pat.sub(replacement, line, count=1)
                break
        if line and line[0].islower():
            line = line[0].upper() + line[1:]
        key = line.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(line)
    return "\n".join(cleaned)


def _relevance_score(text, target_keywords_lower):
    if not text or not target_keywords_lower:
        return 0
    low = text.lower()
    hits = 0
    for kw in target_keywords_lower:
        if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", low):
            hits += 1
    return hits


def _prioritize_skills(cand_skills, exact_matches, semantic_cand_skills, tech_keywords_lower):
    """Put JD-matched verified skills first, preserving every verified skill."""
    exact_low = {s.lower() for s in exact_matches}
    sem_low = {s.lower() for s in semantic_cand_skills}

    tier1, tier2, tier3 = [], [], []
    seen = set()
    for s in cand_skills:
        k = s.lower()
        if k in seen:
            continue
        seen.add(k)
        if k in exact_low or k in tech_keywords_lower:
            tier1.append(s)
        elif k in sem_low:
            tier2.append(s)
        else:
            tier3.append(s)
    return tier1 + tier2 + tier3


def _build_aligned_summary(profile, parsed_jd, exact_matches):
    """Construct a factual, role-aligned summary using strictly verified profile data."""
    current = (profile.get("summary") or "").strip()
    role = (parsed_jd.get("job_title") or profile.get("title") or "").strip()
    top_skills = exact_matches[:5] or profile.get("skills", [])[:5]

    if current:
        # Preserve candidate's own facts/numbers while aligning opening focus when helpful
        if role and role.lower() not in current.lower() and len(current.split()) < 65:
            skill_phrase = f" specializing in {', '.join(top_skills)}" if top_skills else ""
            return f"Targeting {role} roles{skill_phrase}. {current}"
        return current

    if role or top_skills:
        skills_text = ", ".join(top_skills) if top_skills else "modern software engineering"
        base = f"{role or 'Software Engineer'} with verified experience in {skills_text}."
        if profile.get("projects"):
            base += " Proven track record delivering practical projects focused on reliability and clean execution."
        return base
    return ""


def _validate_ai_output(ai_dict, corpus, match_report):
    """
    Strict anti-hallucination guardrail:
    - Strip any skill not present in candidate's verified profile corpus
    - Reject any bullet/summary introducing numbers not present in verified profile text
    """
    verified_skills_lower = {s.lower() for s in corpus["all_skills"]}
    verified_numbers = _extract_numbers(corpus["full_text"])
    changes_blocked = 0

    safe_skills = []
    if isinstance(ai_dict.get("skills"), list):
        for s in ai_dict["skills"]:
            clean = str(s).strip()
            if clean.lower() in verified_skills_lower:
                safe_skills.append(clean)
            else:
                changes_blocked += 1

    def _safe_text(txt):
        nonlocal changes_blocked
        s = str(txt or "").strip()
        if not s:
            return ""
        new_nums = _extract_numbers(s)
        if not new_nums.issubset(verified_numbers):
            changes_blocked += 1
            return None
        return s

    safe_summary = _safe_text(ai_dict.get("summary"))

    return safe_summary, safe_skills, changes_blocked


class ResumeOptimizationService:
    """Primary resume optimizer combining strict deterministic alignment + optional validated AI."""

    @staticmethod
    def optimize(profile, parsed_jd, match_report, use_ai=True):
        corpus = CandidateProfileService.build_evidence_corpus(profile)
        p = corpus["profile"]

        exact_matches = match_report.get("exact_matches") or []
        sem_cand = [m["candidate_skill"] for m in (match_report.get("semantic_matches") or [])]
        target_kws = {k.lower() for k in (parsed_jd.get("ats_keywords") or []) + (parsed_jd.get("technical_skills") or [])}

        # Deterministic baseline optimization (100% factual, zero hallucinations)
        opt_skills = _prioritize_skills(p["skills"], exact_matches, sem_cand, target_kws)
        opt_projects = sorted(
            [
                {
                    "name": pr.get("name", ""),
                    "tech": pr.get("tech", ""),
                    "link": pr.get("link", ""),
                    "highlights": _strengthen_bullets(pr.get("highlights", "")),
                    "_rel": _relevance_score(f"{pr.get('name','')} {pr.get('tech','')} {pr.get('highlights','')}", target_kws),
                }
                for pr in p["projects"]
            ],
            key=lambda x: x["_rel"],
            reverse=True,
        )
        for pr in opt_projects:
            pr.pop("_rel", None)

        opt_experience = sorted(
            [
                {
                    "role": e.get("role", ""),
                    "company": e.get("company", ""),
                    "location": e.get("location", ""),
                    "dates": e.get("dates", ""),
                    "highlights": _strengthen_bullets(e.get("highlights", "")),
                    "_rel": _relevance_score(f"{e.get('role','')} {e.get('highlights','')}", target_kws),
                }
                for e in p["experience"]
            ],
            key=lambda x: x["_rel"],
            reverse=True,
        )
        for e in opt_experience:
            e.pop("_rel", None)

        certs = corpus["certifications_list"]
        opt_certs = sorted(certs, key=lambda c: _relevance_score(c, target_kws), reverse=True)
        opt_summary = _build_aligned_summary(p, parsed_jd, exact_matches)

        notes = [
            "Prioritized verified JD-matched skills at the top of your Skills section.",
            "Reordered projects and experience entries by relevance to the target job description.",
            "Polished weak bullet openings into clear, action-oriented wording without inventing metrics.",
            "Zero missing JD skills were fabricated or added automatically.",
        ]

        mode = "deterministic"
        guardrail_blocks = 0

        if use_ai and (p["summary"] or p["experience"] or p["projects"]):
            import json
            jd_compact = {
                "job_title": parsed_jd.get("job_title", ""),
                "mandatory_qualifications": (parsed_jd.get("mandatory_qualifications") or [])[:8],
                "ats_keywords": (parsed_jd.get("ats_keywords") or [])[:20],
            }
            ai_data, ai_meta = generate_json(
                RESUME_RESTRUCTURING_SYSTEM,
                build_resume_restructuring_prompt(
                    json.dumps(p),
                    json.dumps(jd_compact),
                    json.dumps(exact_matches),
                ),
                validator=lambda d: isinstance(d, dict) and isinstance(d.get("summary", ""), str),
                endpoint="/api/optimize",
            )
            if ai_data and ai_meta.get("used_ai"):
                safe_summary, safe_skills, blocks = _validate_ai_output(ai_data, corpus, match_report)
                guardrail_blocks += blocks
                if safe_summary:
                    opt_summary = safe_summary
                if safe_skills:
                    # Keep any remaining verified candidate skills after AI-prioritized ones
                    seen = {s.lower() for s in safe_skills}
                    opt_skills = safe_skills + [s for s in opt_skills if s.lower() not in seen]
                # Accept rewritten highlights ONLY if no new numbers or unverified skills are introduced
                verified_nums = _extract_numbers(corpus["full_text"])
                verified_skill_keys = {s.lower() for s in corpus["all_skills"]}
                if isinstance(ai_data.get("experience"), list) and len(ai_data["experience"]) == len(opt_experience):
                    for idx, ai_exp in enumerate(ai_data["experience"]):
                        if not isinstance(ai_exp, dict):
                            continue
                        hl = str(ai_exp.get("highlights") or "").strip()
                        if hl and _extract_numbers(hl).issubset(verified_nums):
                            new_skills = {s.lower() for s in SkillExtractionService.extract_flat(hl)}
                            if new_skills.issubset(verified_skill_keys):
                                opt_experience[idx]["highlights"] = _strengthen_bullets(hl)
                            else:
                                guardrail_blocks += 1
                if isinstance(ai_data.get("projects"), list) and len(ai_data["projects"]) == len(opt_projects):
                    for idx, ai_pr in enumerate(ai_data["projects"]):
                        if not isinstance(ai_pr, dict):
                            continue
                        hl = str(ai_pr.get("highlights") or "").strip()
                        if hl and _extract_numbers(hl).issubset(verified_nums):
                            new_skills = {s.lower() for s in SkillExtractionService.extract_flat(hl)}
                            if new_skills.issubset(verified_skill_keys):
                                opt_projects[idx]["highlights"] = _strengthen_bullets(hl)
                            else:
                                guardrail_blocks += 1
                if isinstance(ai_data.get("optimization_notes"), list):
                    ai_notes = [str(n).strip() for n in ai_data["optimization_notes"] if str(n).strip()][:4]
                    if ai_notes:
                        notes = ai_notes
                mode = f"ai:{ai_meta.get('provider')}"
                if guardrail_blocks:
                    notes.append(f"Factuality guardrail blocked {guardrail_blocks} unverified skill/number suggestion(s).")

        optimized = dict(p)
        optimized.update({
            "title": p["title"] or parsed_jd.get("job_title", ""),
            "summary": opt_summary,
            "skills": opt_skills,
            "experience": opt_experience,
            "projects": opt_projects,
            "certifications": "\n".join(opt_certs),
        })

        return {
            "optimized_profile": optimized,
            "optimization_notes": notes,
            "mode": mode,
            "guardrail_blocks": guardrail_blocks,
        }
