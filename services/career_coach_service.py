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
    "You are RoleCraft AI Career Coach — warm, optimistic, practical, and encouraging. "
    "Always open by highlighting a real strength from the candidate's verified profile before suggesting "
    "simple, confidence-building next steps. Never fabricate skills or metrics. "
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
        if any(w in ql for w in ("strength", "good", "strong", "highlight", "best", "proud")):
            top_sk = ", ".join((exact or skills or ["problem-solving"])[:5])
            top_proj = projects[0].get("name", "") if projects else ""
            reply = (
                f"You have a great foundation for {role}! Your strongest verified signals are {top_sk}"
                + (f" — especially backed by your project '{top_proj}'." if top_proj else ".")
                + " Lead with those right at the top of your summary so recruiters spot your fit in seconds."
            )
            steps = [
                "Move your highest-matching skills to the very front of your Skills section.",
                "Feature your most role-relevant project first with a crisp outcome line.",
                "Echo 2–3 exact role terms naturally in your opening summary sentence.",
            ]
        elif any(w in ql for w in ("gap", "missing", "learn", "roadmap", "skill")):
            if missing:
                reply = (
                    f"Great news: for {role}, you already bring {', '.join(exact[:5]) or 'solid core foundations'}. "
                    f"Think of {', '.join(missing[:5])} as high-impact growth opportunities — even one small project or hands-on demo makes a big difference!"
                )
                steps = [f"Pick up the essentials of {s} and build a quick portfolio example." for s in missing[:3]]
            else:
                reply = f"You already showcase {len(skills)} verified skill(s) ({', '.join(skills[:6]) or 'ready to add more!'}). Paste a target Job Description above and I'll spotlight your closest matches and fastest wins for {role}."
                steps = ["Click 'Try Sample JD' or paste a target role to see your strongest matches.", "Tie each top skill to at least one project or experience bullet."]
        elif any(w in ql for w in ("project", "build", "portfolio")):
            if projects:
                reply = f"You already have {len(projects)} great project(s) to showcase ({', '.join(pr.get('name','') for pr in projects[:3] if pr.get('name'))})! A quick polish highlighting architecture, tools, and your exact contribution will make them shine even brighter."
            else:
                reply = f"Even 2 focused projects tailored to {role} can give you a huge edge! Start small with something real showing API/UI flow, clean structure, and live deployment."
            steps = [
                f"Put projects using {', '.join(exact[:3]) or 'your strongest core stack'} right at the top.",
                "Highlight one real technical challenge you solved and what you learned.",
                "Share a live demo or clean GitHub README so reviewers can explore easily.",
            ]
        elif any(w in ql for w in ("interview", "prepare", "question")):
            reply = f"You're closer than you think for {role} interviews! Lead confidently with your {projects[0].get('name', 'favorite project') if projects else 'hands-on builds'} and refresh core ideas across {', '.join((exact or skills or ['DSA', 'SQL'])[:4])}."
            steps = [
                "Practice 5–8 role-specific rounds inside the Career Hub Interview Simulator.",
                "Keep 3 short STAR stories ready (a tricky bug, teamwork win, and proud build).",
                "Walk through each resume bullet aloud so every detail feels effortless.",
            ]
        else:
            reply = (
                f"You're building strong momentum for '{role}' with {len(skills)} skill(s), {len(projects)} project(s), and {len(p.get('experience') or [])} experience entry/entries! "
                f"Aligning your summary and top project bullets {'around ' + ', '.join(exact[:4]) if exact else 'with clear technical highlights'} is the fastest way to stand out."
            )
            steps = [
                "Analyze a target JD to celebrate your matches and spot quick wins.",
                "Use Optimize Resume to surface your strongest verified skills and projects first.",
                "Review the Fact Guard badge, then export your crisp PDF or DOCX.",
            ]

        if missing and len(steps) < 4:
            steps.append(f"Keep your resume rock-solid: add {', '.join(missing[:3])} once you've tried them hands-on.")

        return {
            "reply": reply,
            "action_steps": steps[:5],
            "mode": "deterministic",
            "model": "local-smart-coach",
            "note": "Live Gemini coaching activates automatically whenever GEMINI_API_KEY is configured on the server.",
        }
