"""
CareerCoachService — Contextual AI Career Coach grounded in the authenticated
user's verified master profile and optional active Job Description.

Security:
- Treats user questions and JD text as untrusted data (prompt-injection fenced).
- Never exposes another user's profile or data.
- Clearly indicates whether response came from a live LLM or local rule guidance.
"""

import json
import re

from services.ai_provider_service import AIProviderService
from services.candidate_profile_service import CandidateProfileService
from services.jd_parsing_service import JDParsingService
from services.prompts import SAFETY_PREAMBLE, _wrap_untrusted
from services.skill_matching_service import SkillMatchingService

COACH_SYSTEM = (
    f"{SAFETY_PREAMBLE}\n"
    "You are RoleCraft AI Career Coach. Give concise, practical, truthful career advice "
    "grounded strictly in the candidate's verified profile and target job description. "
    "Return JSON: {\"reply\": string, \"action_steps\": string[]}."
)


class CareerCoachService:
    """Answers role, skill-gap, project, resume, and interview coaching questions."""

    @staticmethod
    def respond(question, profile, jd_text="", target_role="", user_id=None):
        q = str(question or "").strip()
        if not q:
            raise ValueError("Ask a career, skill-gap, project, or resume question.")
        if len(q) > 2000:
            q = q[:2000]

        p = CandidateProfileService.normalize_profile(profile or {})
        parsed_jd = JDParsingService.parse(jd_text or "", use_ai=False) if len(jd_text or "") >= 15 else {}
        role = (target_role or parsed_jd.get("job_title") or p.get("title") or "your target role").strip()
        match = SkillMatchingService.match(p, parsed_jd) if parsed_jd else {"exact_matches": [], "missing_skills": []}

        if AIProviderService.status()["configured"]:
            prompt = (
                f"USER_QUESTION: {q}\n"
                f"TARGET_ROLE: {role}\n"
                f"VERIFIED_PROFILE: {json.dumps(p)[:3500]}\n"
                f"MATCHED_SKILLS: {json.dumps(match.get('exact_matches') or [])}\n"
                f"MISSING_SKILLS: {json.dumps(match.get('missing_skills') or [])}\n"
                + (_wrap_untrusted(jd_text, limit=3000) if jd_text else "")
            )
            ai_data, meta = AIProviderService.complete_json(
                COACH_SYSTEM,
                prompt,
                validator=lambda d: isinstance(d.get("reply"), str) and len(d["reply"].strip()) >= 10,
                user_id=user_id,
                endpoint="/api/ai/career-coach",
            )
            if ai_data and meta.get("used_ai"):
                return {
                    "reply": ai_data["reply"].strip(),
                    "action_steps": [str(s).strip() for s in (ai_data.get("action_steps") or []) if str(s).strip()][:5],
                    "mode": f"ai:{meta['provider']}",
                    "model": meta.get("model"),
                }

        # Honest deterministic coaching grounded in actual profile + JD
        ql = q.lower()
        exact = match.get("exact_matches") or []
        missing = match.get("missing_skills") or []
        skills = p.get("skills") or []
        projects = p.get("projects") or []

        steps = []
        if any(w in ql for w in ("gap", "missing", "learn", "roadmap", "skill")):
            if missing:
                reply = f"For {role}, your verified profile already covers {', '.join(exact[:5]) or 'core foundations'}. The top gaps flagged in the target JD are: {', '.join(missing[:6])}."
                steps = [f"Study fundamentals of {s} and build a small demo proving it." for s in missing[:3]]
            else:
                reply = f"You currently list {len(skills)} skills ({', '.join(skills[:6]) or 'none yet'}). Paste a full target Job Description above so I can pinpoint exact mandatory skill gaps for {role}."
                steps = ["Paste a target JD in the AI Studio to calculate exact gaps.", "Link each key skill to at least one project bullet."]
        elif any(w in ql for w in ("project", "build", "portfolio")):
            if projects:
                reply = f"You have {len(projects)} project(s) listed ({', '.join(pr.get('name','') for pr in projects[:3] if pr.get('name'))}). Tailor each description by highlighting architecture, stack choices, and verified outcomes."
            else:
                reply = f"Add 2–3 hands-on projects targeted at {role} showing end-to-end engineering (data/storage, API or UI, testing, and deployment)."
            steps = [
                f"Prioritize projects mentioning {', '.join(exact[:3]) or 'your strongest core stack'}.",
                "Explain one technical trade-off or bottleneck you actually solved.",
                "Include live demo or GitHub README with setup instructions.",
            ]
        elif any(w in ql for w in ("interview", "prepare", "question")):
            reply = f"To prepare for {role} interviews, practice explaining your {projects[0].get('name', 'strongest project') if projects else 'core projects'} and review core concepts in {', '.join((exact or skills or ['DSA', 'SQL'])[:4])}."
            steps = [
                "Use the Career Hub Interview Simulator (8 or 12 questions) for your exact role track.",
                "Prepare 3 STAR stories covering a hard bug, teamwork, and ownership.",
                "Review every bullet on your resume so you can defend each claim deeply.",
            ]
        else:
            reply = (
                f"Based on your profile ({len(skills)} skills, {len(projects)} project(s), {len(p.get('experience') or [])} experience entries) "
                f"and target role '{role}', focus first on aligning your summary, top skills, and most relevant project bullets "
                f"{'with ' + ', '.join(exact[:4]) if exact else 'with clear technical specifics'}."
            )
            steps = [
                "Run Analyze Job Description to separate mandatory vs preferred skills.",
                "Use Optimize Resume to reorder verified skills and projects without fabricating facts.",
                "Verify every rewritten line passes the Fact Validator before exporting PDF/DOCX.",
            ]

        if missing and len(steps) < 4:
            steps.append(f"Avoid listing unverified missing skills ({', '.join(missing[:3])}) until you have practiced them.")

        return {
            "reply": reply,
            "action_steps": steps[:5],
            "mode": "deterministic",
            "model": "local-rule-engine",
            "note": "Set GEMINI_API_KEY (or OPENAI_API_KEY) on the server for conversational LLM coaching.",
        }
