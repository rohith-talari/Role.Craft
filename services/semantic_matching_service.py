"""
SemanticMatchingService — Explainable Hybrid ATS Intelligence Engine.

Default configurable weights (total = 100%):
- Technical skill alignment:    35%
- Experience alignment:         25%
- Responsibilities alignment:   15%
- Education & certifications:   10%
- Relevant projects:            10%
- Additional role keywords:      5%

Career-stage aware (`student`, `fresher`, `intern`, `experienced`):
Entry-level / student / intern candidates are NEVER unfairly penalized for
lacking full-time work experience — project proof helps satisfy experience depth.

Uses real dense embeddings (OpenAI / Gemini) when an API key is configured,
otherwise falls back transparently to deterministic lexical + token cosine similarity.
"""

import math
import re
from collections import Counter

from services.ai_provider_service import AIProviderService
from services.candidate_profile_service import CandidateProfileService
from services.jd_parsing_service import JDParsingService
from services.skill_matching_service import SkillMatchingService

DEFAULT_WEIGHTS = {
    "technical_skills": 35,
    "experience": 25,
    "responsibilities": 15,
    "education_certifications": 10,
    "projects": 10,
    "role_keywords": 5,
}

VALID_STAGES = ("student", "fresher", "intern", "experienced")

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "will", "your", "our", "you", "they", "their", "into", "about",
    "across", "using", "work", "team", "role", "experience", "years", "strong",
    "good", "ability", "skills", "knowledge", "required", "preferred", "plus",
}


def _tokens(text):
    return [
        w for w in re.findall(r"[a-z][a-z0-9+#\-.]{1,}", str(text or "").lower())
        if w not in _STOPWORDS and len(w) >= 2
    ]


def _lexical_cosine(text_a, text_b):
    ca, cb = Counter(_tokens(text_a)), Counter(_tokens(text_b))
    if not ca or not cb:
        return 0.0
    common = set(ca) & set(cb)
    dot = sum(ca[t] * cb[t] for t in common)
    na = math.sqrt(sum(v * v for v in ca.values()))
    nb = math.sqrt(sum(v * v for v in cb.values()))
    return round(dot / max(1e-9, na * nb), 4)


def _vector_cosine(va, vb):
    if not va or not vb or len(va) != len(vb):
        return 0.0
    dot = sum(a * b for a, b in zip(va, vb))
    na = math.sqrt(sum(a * a for a in va))
    nb = math.sqrt(sum(b * b for b in vb))
    return round(dot / max(1e-9, na * nb), 4)


def _normalize_weights(custom_weights):
    if not isinstance(custom_weights, dict):
        return dict(DEFAULT_WEIGHTS)
    merged = {}
    for k, default_v in DEFAULT_WEIGHTS.items():
        try:
            merged[k] = max(0.0, float(custom_weights.get(k, default_v)))
        except (TypeError, ValueError):
            merged[k] = float(default_v)
    total = sum(merged.values())
    if total <= 0:
        return dict(DEFAULT_WEIGHTS)
    # Normalize to sum to 100
    return {k: round((v / total) * 100.0, 2) for k, v in merged.items()}


def _find_evidence_snippet(skill, corpus):
    """Find actual resume text proving a matched skill."""
    pat = re.compile(rf"(?<![a-z0-9]){re.escape(skill)}(?![a-z0-9])", re.IGNORECASE)
    for source_name, text in (
        ("experience", corpus["experience_text"]),
        ("projects", corpus["project_text"]),
        ("summary", corpus["profile"].get("summary", "")),
        ("skills", ", ".join(corpus["listed_skills"])),
        ("certifications", "\n".join(corpus["certifications_list"])),
    ):
        for line in str(text or "").splitlines():
            if pat.search(line):
                snippet = line.strip()[:140]
                return {"source": source_name, "snippet": snippet}
    return {"source": "skills", "snippet": skill}


def _categorize_jd_skills(parsed_jd):
    """Classify extracted JD skills cleanly into mandatory, preferred, and bonus."""
    mandatory = list(parsed_jd.get("mandatory_skills") or parsed_jd.get("technical_skills") or [])
    preferred = list(parsed_jd.get("preferred_skill_tags") or [])
    raw_pref_text = " ".join(parsed_jd.get("preferred_qualifications") or [])
    bonus = []
    if re.search(r"\b(bonus|nice to have|plus|optional|good to have)\b", raw_pref_text, re.I):
        bonus = [s for s in preferred if s.lower() in raw_pref_text.lower()][:6]
    mand_low = {s.lower() for s in mandatory}
    bonus_low = {s.lower() for s in bonus}
    preferred = [s for s in preferred if s.lower() not in mand_low and s.lower() not in bonus_low]
    return {"mandatory": mandatory, "preferred": preferred, "bonus": bonus}


class SemanticMatchingService:
    """Explainable hybrid ATS intelligence engine supporting embeddings & career stages."""

    @staticmethod
    def analyze(profile, jd_text, parsed_jd=None, custom_weights=None, career_stage="fresher", use_embeddings=True):
        corpus = CandidateProfileService.build_evidence_corpus(profile)
        p = corpus["profile"]
        stage = str(career_stage or "fresher").strip().lower()
        if stage not in VALID_STAGES:
            stage = "fresher"

        if parsed_jd is None:
            parsed_jd = JDParsingService.parse(jd_text or "", use_ai=False)

        weights = _normalize_weights(custom_weights)
        skill_match = SkillMatchingService.match(p, parsed_jd)
        tiers = _categorize_jd_skills(parsed_jd)

        # Hybrid semantic similarity: dense embeddings if AI key configured, else lexical cosine
        semantic_sim = _lexical_cosine(corpus["full_text"], jd_text or " ".join(parsed_jd.get("ats_keywords") or []))
        similarity_mode = "lexical_cosine"
        if use_embeddings and jd_text and AIProviderService.status()["configured"]:
            embs = AIProviderService.embeddings([corpus["full_text"][:3500], str(jd_text)[:3500]])
            if embs and len(embs) == 2:
                semantic_sim = max(0.0, _vector_cosine(embs[0], embs[1]))
                similarity_mode = f"embeddings:{AIProviderService.status()['provider']}"

        # 1. Technical Skill Alignment (default 35%)
        exact = skill_match.get("exact_matches") or []
        sem_matches = skill_match.get("semantic_matches") or []
        total_req = max(1, skill_match.get("total_required") or len(tiers["mandatory"]) or 1)
        skill_ratio = min(1.0, (len(exact) + 0.4 * len(sem_matches)) / total_req)
        skill_pts = round(skill_ratio * weights["technical_skills"], 1)

        # 2. Experience Alignment (default 25%, career-stage aware!)
        exp_count = len(p["experience"])
        proj_count = len(p["projects"])
        if stage in ("student", "fresher", "intern"):
            # Do NOT unfairly penalize entry-level applicants with 0 full-time roles
            if exp_count >= 1:
                exp_ratio = min(1.0, 0.78 + 0.22 * _lexical_cosine(corpus["experience_text"] + " " + corpus["project_text"], jd_text or ""))
                exp_expl = f"{exp_count} internship/experience entry plus {proj_count} project(s) evaluated under {stage} rubric."
            elif proj_count >= 2:
                exp_ratio = min(0.92, 0.72 + 0.2 * _lexical_cosine(corpus["project_text"], jd_text or ""))
                exp_expl = f"Evaluated as {stage}: {proj_count} strong project(s) count as hands-on proof without penalizing missing full-time roles."
            else:
                exp_ratio = 0.45 if proj_count == 1 else 0.2
                exp_expl = f"Evaluated as {stage}: add 2+ technical projects to strengthen practical proof."
        else:
            if exp_count >= 2:
                exp_ratio = min(1.0, 0.55 + 0.45 * _lexical_cosine(corpus["experience_text"], jd_text or "") * 1.4)
            elif exp_count == 1:
                exp_ratio = min(0.85, 0.45 + 0.4 * _lexical_cosine(corpus["experience_text"], jd_text or "") * 1.3)
            else:
                exp_ratio = 0.15
            exp_expl = f"{exp_count} experience entry/entries evaluated against experienced-role expectations."
        exp_pts = round(exp_ratio * weights["experience"], 1)

        # 3. Responsibilities Alignment (default 15%)
        resp_text = " ".join(parsed_jd.get("responsibilities") or []) or jd_text or ""
        resp_sim = max(semantic_sim, _lexical_cosine(corpus["experience_text"] + " " + corpus["project_text"], resp_text))
        resp_ratio = min(1.0, resp_sim * 1.65)
        resp_pts = round(resp_ratio * weights["responsibilities"], 1)

        # 4. Education & Certifications (default 10%)
        edu_count = len(p["education"])
        cert_count = len(corpus["certifications_list"])
        edu_ratio = (0.75 if edu_count else 0.0) + (0.25 if cert_count else 0.0)
        edu_pts = round(min(1.0, edu_ratio) * weights["education_certifications"], 1)

        # 5. Relevant Projects (default 10%)
        if proj_count == 0:
            proj_ratio = 0.0
        else:
            proj_sim = _lexical_cosine(corpus["project_text"], " ".join(tiers["mandatory"]) + " " + (jd_text or "")[:1200])
            proj_ratio = min(1.0, 0.4 + 0.6 * min(1.0, proj_sim * 1.9))
        proj_pts = round(proj_ratio * weights["projects"], 1)

        # 6. Additional Role Keywords (default 5%)
        ats_kws = parsed_jd.get("ats_keywords") or []
        if ats_kws:
            low_full = corpus["full_text"].lower()
            hits = sum(1 for kw in ats_kws if kw.lower() in low_full)
            kw_ratio = hits / len(ats_kws)
        else:
            kw_ratio = 0.5
        kw_pts = round(kw_ratio * weights["role_keywords"], 1)

        overall = round(min(100.0, skill_pts + exp_pts + resp_pts + edu_pts + proj_pts + kw_pts), 1)
        label = (
            "Strong Match — Ready to Stand Out!"
            if overall >= 78
            else ("Great Foundation — Easy Wins Ahead" if overall >= 55 else "Solid Starting Point — Easy to Tailor")
        )

        # Evidence per matched skill
        evidence = [
            {"skill": sk, **_find_evidence_snippet(sk, corpus)}
            for sk in exact[:20]
        ]

        missing_mandatory = [s for s in skill_match.get("missing_skills") or [] if s in tiers["mandatory"] or s not in tiers["preferred"]]
        missing_preferred = [s for s in tiers["preferred"] if s.lower() not in {x.lower() for x in corpus["all_skills"]}]

        recs = []
        if missing_mandatory:
            recs.append(f"Quick wins to build or highlight: {', '.join(missing_mandatory[:5])}. Add any you've already practiced so recruiters don't miss them.")
        if missing_preferred:
            recs.append(f"Bonus skills that can give you an extra edge: {', '.join(missing_preferred[:4])}.")
        if proj_count < 2:
            recs.append("Adding 2+ role-aligned projects (stack, what you built, and real outcome) is one of the fastest ways to boost confidence and fit.")
        if stage in ("student", "fresher", "intern"):
            recs.append(f"Using our {stage}-friendly rubric: your hands-on projects and coursework shine right alongside internships.")
        if not recs:
            recs.append("Fantastic alignment across your skills, projects, and JD responsibilities — you're in great shape to apply!")

        return {
            "overall_score": overall,
            "label": label,
            "career_stage": stage,
            "similarity_mode": similarity_mode,
            "semantic_similarity": round(semantic_sim * 100, 1),
            "weights": weights,
            "breakdown": [
                {"key": "technical_skills", "label": "Technical Skill Alignment", "score": skill_pts, "max": weights["technical_skills"], "explanation": f"{len(exact)} exact + {len(sem_matches)} related match(es) out of {total_req} required skills."},
                {"key": "experience", "label": "Experience Alignment", "score": exp_pts, "max": weights["experience"], "explanation": exp_expl},
                {"key": "responsibilities", "label": "Responsibilities Alignment", "score": resp_pts, "max": weights["responsibilities"], "explanation": f"Hybrid similarity between your bullets and JD duties ({round(resp_ratio * 100)}%)."},
                {"key": "education_certifications", "label": "Education & Certifications", "score": edu_pts, "max": weights["education_certifications"], "explanation": f"{edu_count} education entry/entries and {cert_count} certification(s) listed."},
                {"key": "projects", "label": "Relevant Projects", "score": proj_pts, "max": weights["projects"], "explanation": f"{proj_count} project(s) evaluated for technical stack relevance."},
                {"key": "role_keywords", "label": "Role-Specific Keywords", "score": kw_pts, "max": weights["role_keywords"], "explanation": f"Keyword coverage: {round(kw_ratio * 100)}% of {len(ats_kws)} extracted terms."},
            ],
            "skill_tiers": tiers,
            "matched_skills": exact,
            "semantic_matches": sem_matches,
            "missing_mandatory": missing_mandatory,
            "missing_preferred": missing_preferred,
            "evidence": evidence,
            "recommendations": recs,
            "disclaimer": "Internal hybrid compatibility estimate — not an employer ATS score or guarantee of interview selection.",
        }
