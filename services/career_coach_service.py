"""
CareerCoachService — Full multi-turn AI Career Coach powered by Gemini / OpenAI,
grounded strictly in the authenticated user's verified master profile, active JD,
skill-match breakdown, and recent conversation history.

Capabilities:
- Multi-turn memory (`history`) across follow-up questions
- Copy-ready `example_snippet` (bullets, summaries, cold DMs, interview answers)
- Dynamic clickable `follow_up_prompts` for smooth conversation flow
- Prompt-injection fenced untrusted data handling
- Honest fallback to local smart coaching when no API key is active
"""

import json

from services.ai_provider_service import AIProviderService
from services.candidate_profile_service import CandidateProfileService
from services.jd_parsing_service import JDParsingService
from services.prompts import SAFETY_PREAMBLE, _wrap_untrusted
from services.skill_matching_service import SkillMatchingService

COACH_SYSTEM = (
    f"{SAFETY_PREAMBLE}\n"
    "You are RoleCraft AI Career Coach — a warm, sharp, optimistic, senior career mentor.\n"
    "RULES:\n"
    "- Speak naturally, clearly, and encouragingly — celebrate verified strengths before suggesting next steps.\n"
    "- Be specific to THIS candidate's real profile (name, projects, skills, experience, education) and target JD.\n"
    "- Handle ANY career request thoroughly: resume bullet rewrites, summaries, skill-gap roadmaps, project advice, "
    "mock interview questions & sample answers, recruiter cold emails/DMs, cover letter hooks, and career strategy.\n"
    "- Remember earlier turns in the conversation and build smoothly on them.\n"
    "- NEVER invent skills, employers, certifications, or fake metrics/numbers the candidate did not provide.\n"
    "- Always return STRICT valid JSON with keys:\n"
    "  {\n"
    "    \"reply\": \"Helpful, optimistic coaching reply (2-6 crisp sentences, plain text).\",\n"
    "    \"action_steps\": [\"3-5 concrete, achievable next steps\"],\n"
    "    \"example_snippet\": \"Optional copy-ready rewritten bullet, pitch, interview answer, or outreach message (empty string if not needed)\",\n"
    "    \"follow_up_prompts\": [\"2-3 short natural follow-up questions the user might ask next\"]\n"
    "  }"
)


def _clean_list(items, max_items=5, max_len=240):
    out = []
    if isinstance(items, list):
        for s in items:
            txt = str(s or "").strip()
            if txt:
                out.append(txt[:max_len])
            if len(out) >= max_items:
                break
    return out


class CareerCoachService:
    """Full multi-turn AI Career Coach grounded in profile + JD + conversation history."""

    @staticmethod
    def respond(question, profile, jd_text="", target_role="", company="", career_stage="fresher", history=None, user_id=None):
        q = str(question or "").strip()
        if not q:
            raise ValueError("Ask a career, skill-gap, project, interview, or resume question.")
        if len(q) > 2500:
            q = q[:2500]

        p = CandidateProfileService.normalize_profile(profile or {})
        parsed_jd = JDParsingService.parse(jd_text or "", use_ai=False) if len(jd_text or "") >= 15 else {}
        role = (target_role or parsed_jd.get("job_title") or p.get("title") or "your target role").strip()
        comp = (company or parsed_jd.get("company") or "").strip()
        stage = (career_stage or "fresher").strip().lower()
        match = SkillMatchingService.match(p, parsed_jd) if parsed_jd else {"exact_matches": [], "missing_skills": []}

        ai_status = AIProviderService.status()
        fallback_reason = "no_api_key"
        if ai_status["configured"]:
            context_block = (
                f"CANDIDATE CONTEXT:\n"
                f"- Target Role: {role}" + (f" at {comp}" if comp else "") + "\n"
                f"- Career Stage: {stage}\n"
                f"- Verified Skills: {json.dumps(p.get('skills') or [])}\n"
                f"- Matched JD Skills: {json.dumps(match.get('exact_matches') or [])}\n"
                f"- Missing JD Skills (DO NOT invent these on resume): {json.dumps(match.get('missing_skills') or [])}\n"
                f"- Verified Profile JSON: {json.dumps(p)[:4500]}\n"
                + (f"- Active JD:\n{_wrap_untrusted(jd_text, limit=3500)}\n" if jd_text else "")
            )

            # Build true multi-turn message list with context attached cleanly to the first user message
            turns = []
            if isinstance(history, list):
                for item in history[-10:]:
                    if not isinstance(item, dict):
                        continue
                    r = "assistant" if str(item.get("role") or "").lower() in ("assistant", "model", "coach") else "user"
                    c = str(item.get("content") or "").strip()
                    if c:
                        turns.append({"role": r, "content": c[:2000]})

            # Strip any leading assistant message so Gemini's turn list always starts with "user"
            while turns and turns[0]["role"] != "user":
                turns.pop(0)

            if turns:
                turns[0] = {"role": "user", "content": context_block + "\nUSER MESSAGE:\n" + turns[0]["content"]}
                turns.append({"role": "user", "content": q})
            else:
                turns = [{"role": "user", "content": context_block + "\nUSER MESSAGE:\n" + q}]

            ai_data, meta = AIProviderService.chat_json(
                COACH_SYSTEM,
                turns,
                validator=lambda d: isinstance(d.get("reply"), str) and len(d["reply"].strip()) >= 10,
                user_id=user_id,
                endpoint="/api/ai/career-coach",
                timeout=25,
                temperature=0.45,
            )
            if ai_data and meta.get("used_ai"):
                return {
                    "reply": ai_data["reply"].strip(),
                    "action_steps": _clean_list(ai_data.get("action_steps"), max_items=5),
                    "example_snippet": str(ai_data.get("example_snippet") or "").strip()[:1400],
                    "follow_up_prompts": _clean_list(ai_data.get("follow_up_prompts"), max_items=3, max_len=110),
                    "mode": f"ai:{meta['provider']}",
                    "model": meta.get("model"),
                    "turns_used": len(turns),
                }
            fallback_reason = meta.get("reason") or "ai_unavailable"

        # Honest local fallback coach (always helpful, optimistic & strictly factual)
        ql = q.lower()
        exact = match.get("exact_matches") or []
        missing = match.get("missing_skills") or []
        skills = p.get("skills") or []
        projects = p.get("projects") or []
        top_sk = ", ".join((exact or skills or ["your core stack"])[:5])
        top_proj = projects[0].get("name", "") if projects else ""

        snippet = ""
        follow_ups = [
            f"Give me a mock interview question for {role}",
            "Draft a crisp cold DM to a recruiter",
            "Build me a 7-day prep plan",
        ]

        if any(w in ql for w in ("dm", "email", "cold", "outreach", "cover", "message")):
            company_txt = comp or "your team"
            reply = (
                f"Here's a short, confident outreach note tailored to {role} at {company_txt} — "
                f"grounded directly in your verified stack ({top_sk}). Keep it personal and friendly!"
            )
            snippet = (
                f"Hi [Hiring Manager], I'm excited about the {role} role at {company_txt}. "
                f"I've built hands-on work with {top_sk}"
                + (f", including {top_proj}" if top_proj else "")
                + ". I'd love to share my portfolio and learn how I can contribute to your team. Thanks!"
            )
            steps = [
                "Swap [Hiring Manager] with the real recruiter or engineering lead's name.",
                "Attach your tailored PDF resume or include your GitHub/live demo link.",
                "Send one polite follow-up after 4–5 business days.",
            ]
            follow_ups = ["Make this outreach message even shorter", "Write a matching LinkedIn headline", "What projects should I link in it?"]
        elif any(w in ql for w in ("bullet", "rewrite", "summary", "polish")):
            reply = (
                f"Your work already has solid substance — starting each line with a crisp action verb and naming the real tech ({top_sk}) makes recruiters stop and read!"
            )
            snippet = (
                f"Built and maintained {top_proj or 'a role-aligned application'} using {top_sk}, "
                "focusing on clean architecture, reliable functionality, and clear documentation."
            )
            steps = [
                "Use the Improve Summary or Improve Projects buttons in section 03 for full fact-checked rewrites.",
                "Lead with Action Verb + What You Built + Real Tech Used.",
                "Add a real metric only if you measured it directly.",
            ]
            follow_ups = ["Write a stronger opening summary", "What are my biggest strengths for this role?", "Give me a mock interview question"]
        elif any(w in ql for w in ("plan", "7-day", "7 day", "week", "roadmap", "study")):
            focus_gaps = ", ".join(missing[:3]) if missing else top_sk
            reply = (
                f"A focused 7-day sprint can boost your confidence massively for {role}! "
                f"Combine quick polishing of your strengths ({top_sk}) with hands-on practice on {focus_gaps}."
            )
            steps = [
                "Day 1–2: Tailor your resume summary & top project bullets to the JD.",
                f"Day 3–4: Practice core fundamentals and build a mini-demo around {missing[0] if missing else (skills[0] if skills else 'your core stack')}.",
                "Day 5: Run 8 mock interview questions in Career Hub.",
                "Day 6–7: Refine your answers, verify your PDF/DOCX export, and apply with confidence!",
            ]
            follow_ups = ["Give me a mock interview question now", "Draft a recruiter cold DM", "Which project should I polish first?"]
        elif any(w in ql for w in ("strength", "good", "strong", "highlight", "best", "proud")):
            reply = (
                f"You have a great foundation for {role}! Your strongest verified signals are {top_sk}"
                + (f" — especially backed by '{top_proj}'." if top_proj else ".")
                + " Put those right at the top of your summary so recruiters spot your fit in seconds."
            )
            steps = [
                "Move your highest-matching skills to the very front of your Skills section.",
                "Feature your most role-relevant project first with a crisp outcome line.",
                "Echo 2–3 exact role terms naturally in your opening summary sentence.",
            ]
        elif any(w in ql for w in ("gap", "missing", "learn", "skill")):
            if missing:
                reply = (
                    f"Great news: for {role}, you already bring {top_sk}. "
                    f"Think of {', '.join(missing[:5])} as high-impact growth opportunities — even one small hands-on demo makes a big difference!"
                )
                steps = [f"Pick up the essentials of {s} and build a quick portfolio example." for s in missing[:3]]
            else:
                reply = f"You already showcase {len(skills)} verified skill(s) ({top_sk}). Click 'Try Sample JD' or paste a target Job Description above so I can spotlight exact wins for {role}."
                steps = ["Paste a target JD in section 01 to map exact matches.", "Tie each top skill to at least one project or experience bullet."]
        elif any(w in ql for w in ("project", "build", "portfolio")):
            if projects:
                reply = f"You already have {len(projects)} great project(s) to showcase ({', '.join(pr.get('name','') for pr in projects[:3] if pr.get('name'))})! Highlighting architecture, tools, and your real contribution will make them shine."
            else:
                reply = f"Even 2 focused projects tailored to {role} give you a huge edge! Build something end-to-end with clean API/UI flow, README, and live deployment."
            steps = [
                f"Put projects using {', '.join(exact[:3]) or 'your strongest core stack'} first.",
                "Highlight one real technical challenge you solved and what you learned.",
                "Link your live demo or GitHub README clearly.",
            ]
        elif any(w in ql for w in ("interview", "prepare", "question", "mock")):
            reply = f"You're closer than you think for {role} interviews! Here's a great warm-up question grounded in your profile — reply right here with your answer and I'll help sharpen it!"
            snippet = (
                f"Walk me through {top_proj or 'a favorite project you built'} using {top_sk}. "
                "What was the trickiest technical decision or bug you ran into, and how did you solve it?"
            )
            steps = [
                "Use the STAR structure: Situation, Task, Action, and real Result.",
                "Explain trade-offs clearly (why you chose that tool or data model).",
                "Practice 5–8 extra rounds inside the Career Hub Interview Simulator.",
            ]
            follow_ups = ["Give me a harder technical follow-up", "Build me a 7-day prep plan", "What are my biggest strengths?"]
        else:
            reply = (
                f"You're building strong momentum for '{role}' with {len(skills)} skill(s), {len(projects)} project(s), and {len(p.get('experience') or [])} experience entry/entries! "
                f"Highlighting {top_sk} clearly in your summary and top projects is the fastest way to stand out."
            )
            steps = [
                "Analyze a target JD to celebrate your matches and spot quick wins.",
                "Use Optimize Resume to surface your strongest verified skills first.",
                "Ask me to rewrite a bullet, mock-interview you, or draft recruiter outreach!",
            ]

        return {
            "reply": reply,
            "action_steps": steps[:5],
            "example_snippet": snippet,
            "follow_up_prompts": follow_ups[:3],
            "mode": "deterministic",
            "model": "local-smart-coach",
            "fallback_reason": fallback_reason,
            "note": "Live Gemini multi-turn coaching activates automatically whenever GEMINI_API_KEY is active on the server.",
        }
