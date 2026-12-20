"""
CareerIntelligenceService — Modules 4, 5, 6, 7, 8:
- RecruiterPerspectiveSimulator (Recruiter, Technical Interviewer, ATS Parser lenses)
- LinkedInOptimizer (copy-ready headline, about, experience, projects, skills, checklist)
- GitHubAnalyzer (public GitHub REST API — never judges inactivity as poor skill)
- CareerGapAnalyzer (role-vs-profile gap + structured learning roadmap)
- InterviewSimulator (JD-grounded questions + answer evaluator with honest disclaimer)
"""

import json
import re
from datetime import datetime, timezone
import requests

from db import get_connection, init_db
from services.candidate_profile_service import CandidateProfileService
from services.jd_parsing_service import JDParsingService
from services.skill_matching_service import SkillMatchingService
from services.resume_parser_service import ResumeParserService
from services.ats_validation_service import ATSValidationService

ROLE_SKILL_ROADMAPS = {
    "software engineer": ["Python", "C++", "DSA", "Git", "SQL", "REST API", "Docker", "System Design"],
    "full stack developer": ["JavaScript", "TypeScript", "React", "Node.js", "Python", "Flask", "PostgreSQL", "Docker", "Git"],
    "ai/ml engineer": ["Python", "Machine Learning", "PyTorch", "Data Preprocessing", "Model Evaluation", "SQL", "Docker", "FastAPI"],
    "data analyst": ["SQL", "Python", "Excel", "Pandas", "Power BI", "Data Visualization", "Statistics"],
    "backend engineer": ["Python", "FastAPI", "PostgreSQL", "REST API", "Docker", "Redis", "Git", "CI/CD"],
}

LEARNING_TOPICS = {
    "python": ("Core syntax, OOP, generators, testing", "Build a CLI log parser with pytest tests", "2-3 weeks", "docs.python.org / Automate the Boring Stuff"),
    "sql": ("Joins, window functions, indexing, normalization", "Design an analytics schema & benchmark 10 queries", "2 weeks", "SQLBolt / PostgreSQL Tutorial"),
    "postgresql": ("Transactions, indexes, JSONB, query plans", "Migrate a SQLite app to Postgres with migrations", "1-2 weeks", "postgresql.org/docs"),
    "docker": ("Images, Dockerfiles, Compose, networking", "Containerize your Flask/FastAPI + DB stack", "1-2 weeks", "docs.docker.com/get-started"),
    "kubernetes": ("Pods, Deployments, Services, ConfigMaps", "Deploy a 2-service app on local kind/minikube", "3-4 weeks", "kubernetes.io/docs/tutorials"),
    "aws": ("IAM, EC2, S3, Lambda, RDS basics", "Host a serverless API + static frontend", "3-4 weeks", "AWS Skill Builder (free tier)"),
    "react": ("Hooks, state, forms, accessibility, routing", "Build a responsive job-tracker dashboard", "3 weeks", "react.dev/learn"),
    "typescript": ("Types, interfaces, generics, strict mode", "Migrate a JS frontend module to strict TypeScript", "1-2 weeks", "typescriptlang.org/docs"),
    "system design": ("Caching, queues, load balancing, scaling", "Write an RFC for a URL shortener / rate limiter", "4+ weeks", "System Design Primer (GitHub)"),
    "pytorch": ("Tensors, autograd, DataLoader, training loops", "Train & evaluate a text or image classifier", "3-4 weeks", "pytorch.org/tutorials"),
}


class RecruiterPerspectiveService:
    """Evaluates a resume from 3 separate lenses."""

    @staticmethod
    def simulate(profile, jd_text=""):
        p = CandidateProfileService.normalize_profile(profile)
        parsed = ResumeParserService.parse_structured(p, label=p.get("name") or "Resume")
        ats_val = ATSValidationService.evaluate(parsed)

        summary_wc = len((p.get("summary") or "").split())
        proj_cnt = len(p.get("projects") or [])
        exp_cnt = len(p.get("experience") or [])
        skill_cnt = len(p.get("skills") or [])

        recruiter_score = min(100, (25 if summary_wc >= 20 else 10) + (25 if p.get("title") else 5) + (25 if exp_cnt else 10) + (25 if p.get("email") and p.get("phone") else 5))
        tech_score = min(100, (30 if proj_cnt >= 2 else (15 if proj_cnt == 1 else 0)) + (30 if skill_cnt >= 8 else skill_cnt * 3) + (20 if exp_cnt else 5) + (20 if re.search(r"\b\d+(?:%|\+|k|x)\b", parsed["raw_text"], re.I) else 5))

        return {
            "recruiter": {
                "score": recruiter_score,
                "focus": "First impression, clarity, summary, organization",
                "findings": [
                    f"Summary length is {summary_wc} words ({'clear & scannable' if 20 <= summary_wc <= 90 else 'tighten to 20–90 words'}).",
                    f"Target headline: {p.get('title') or 'Missing — add a clear role headline'}.",
                    f"Contact info visible: {'Yes' if p.get('email') and p.get('phone') else 'Incomplete'}.",
                ],
            },
            "technical_interviewer": {
                "score": tech_score,
                "focus": "Technical depth, project implementation, problem solving",
                "findings": [
                    f"{proj_cnt} project(s) listed showing hands-on implementation.",
                    f"{skill_cnt} technical/soft skills declared.",
                    "Quantified engineering impact present." if re.search(r"\b\d+(?:%|\+|k|x)\b", parsed["raw_text"], re.I) else "Add measurable engineering outcomes where truthfully known.",
                ],
            },
            "ats_parser": {
                "score": ats_val["score"],
                "focus": "Readability, section identification, reading order, formatting",
                "findings": [
                    f"Detected {len(parsed.get('detected_headings', []))} standard sections.",
                    f"Reading order: {'Linear single-column' if not parsed['meta']['two_column_detected'] else 'Two-column detected — consider Executive ATS layout'}.",
                    f"Critical issues: {len(ats_val['critical_errors'])}.",
                ],
            },
        }


class LinkedInOptimizerService:
    """Produces copy-ready LinkedIn profile suggestions grounded in verified profile."""

    @staticmethod
    def optimize(profile, target_role=""):
        p = CandidateProfileService.normalize_profile(profile)
        role = (target_role or p.get("title") or "Software Engineer").strip()
        top_skills = p.get("skills", [])[:6]
        headline = f"{role} | {' • '.join(top_skills[:4])}" if top_skills else role
        about = p.get("summary") or f"{role} focused on building reliable solutions using {', '.join(top_skills)}."
        featured = [f"{pr.get('name')} ({pr.get('link')})" if pr.get("link") else pr.get("name") for pr in p.get("projects", []) if pr.get("name")]

        completeness = sum([
            20 if p.get("title") else 0,
            20 if p.get("summary") else 0,
            20 if p.get("skills") else 0,
            15 if p.get("experience") else 0,
            15 if p.get("projects") else 0,
            10 if p.get("certifications") else 0,
        ])
        return {
            "headline": headline[:220],
            "about": about,
            "skills_to_pin": top_skills,
            "featured_items": featured[:4],
            "certifications": [c.strip() for c in (p.get("certifications") or "").splitlines() if c.strip()][:5],
            "completeness_score": completeness,
            "note": "Copy-ready suggestions only — Rolecraft does not modify your LinkedIn account directly.",
        }


class GitHubAnalyzerService:
    """Analyzes publicly accessible GitHub profile & repository metadata via official API."""

    @staticmethod
    def analyze(profile_url_or_username):
        raw = (profile_url_or_username or "").strip()
        m = re.search(r"github\.com/([A-Za-z0-9\-]+)", raw, re.IGNORECASE)
        username = m.group(1) if m else re.sub(r"[^A-Za-z0-9\-]", "", raw)
        if not username:
            raise ValueError("Enter a valid GitHub username or profile URL.")

        headers = {"Accept": "application/vnd.github+json", "User-Agent": "Rolecraft-Career-App"}
        try:
            u_resp = requests.get(f"https://api.github.com/users/{username}", headers=headers, timeout=8)
            if u_resp.status_code == 404:
                raise ValueError(f"GitHub user '{username}' was not found.")
            u_resp.raise_for_status()
            user = u_resp.json()

            r_resp = requests.get(f"https://api.github.com/users/{username}/repos?sort=updated&per_page=12", headers=headers, timeout=8)
            repos = r_resp.json() if r_resp.status_code == 200 and isinstance(r_resp.json(), list) else []
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Could not reach GitHub public API right now ({type(exc).__name__}).")

        languages = sorted({r.get("language") for r in repos if r.get("language")})
        with_desc = sum(1 for r in repos if (r.get("description") or "").strip())
        with_topics = sum(1 for r in repos if r.get("topics"))
        top_repos = [
            {
                "name": r.get("name"),
                "description": r.get("description") or "No description yet",
                "language": r.get("language") or "Mixed",
                "stars": r.get("stargazers_count", 0),
                "url": r.get("html_url"),
            }
            for r in repos[:6]
        ]

        recs = []
        if repos and with_desc < len(repos):
            recs.append(f"Add clear descriptions to {len(repos) - with_desc} repository(ies) so recruiters grasp purpose quickly.")
        if repos and with_topics < max(1, len(repos) // 2):
            recs.append("Add GitHub topic tags to improve discoverability of your tech stack.")
        if not user.get("bio"):
            recs.append("Add a short bio stating your focus role and core languages.")
        recs.append("Pin your 3–4 strongest projects with clean READMEs showing architecture and setup steps.")

        return {
            "username": user.get("login", username),
            "name": user.get("name") or username,
            "bio": user.get("bio") or "",
            "public_repos": user.get("public_repos", 0),
            "followers": user.get("followers", 0),
            "languages": languages,
            "described_ratio": f"{with_desc}/{len(repos)}" if repos else "0/0",
            "top_repos": top_repos,
            "recommendations": recs,
            "note": "Evaluates public repository metadata only. An inactive contribution graph is never interpreted as lack of technical ability.",
        }


class CareerGapService:
    """Compares candidate profile against a target role/JD and builds a learning roadmap."""

    @staticmethod
    def analyze(profile, target_role="", jd_text=""):
        p = CandidateProfileService.normalize_profile(profile)
        role_key = (target_role or p.get("title") or "software engineer").strip().lower()
        if jd_text and len(jd_text.strip()) >= 20:
            parsed_jd = JDParsingService.parse(jd_text, use_ai=False)
        else:
            req_skills = ROLE_SKILL_ROADMAPS.get(role_key) or next(
                (v for k, v in ROLE_SKILL_ROADMAPS.items() if k in role_key or role_key in k),
                ROLE_SKILL_ROADMAPS["software engineer"],
            )
            parsed_jd = {
                "job_title": target_role or "Target Role",
                "mandatory_skills": req_skills,
                "technical_skills": req_skills,
                "soft_skills": [],
                "preferred_skill_tags": [],
            }

        match = SkillMatchingService.match(p, parsed_jd)
        roadmap = []
        for sk in match["missing_skills"][:6]:
            topics, project, effort, res = LEARNING_TOPICS.get(
                sk.lower(),
                (f"Core concepts & practical syntax for {sk}", f"Build a focused mini-project applying {sk}", "2-3 weeks", f"Official {sk} documentation"),
            )
            roadmap.append({
                "skill": sk,
                "priority": "Required by role/JD",
                "why": f"Requested in {parsed_jd.get('job_title', 'target role')} requirements.",
                "proficiency": "Working / Project-ready",
                "topics": topics,
                "suggested_project": project,
                "effort": effort,
                "resources": res,
            })

        return {
            "target_role": parsed_jd.get("job_title", target_role),
            "exact_matches": match["exact_matches"],
            "semantic_matches": match["semantic_matches"],
            "missing_skills": match["missing_skills"],
            "readiness_pct": match["match_percentage"],
            "roadmap": roadmap,
        }


class InterviewSimulatorService:
    """Generates role/JD-grounded interview questions and evaluates candidate answers."""

    @staticmethod
    def generate_questions(role_title, company="", experience_level="fresher", interview_type="technical", profile=None, jd_text=""):
        p = CandidateProfileService.normalize_profile(profile or {})
        skills = p.get("skills", [])[:3] or ["Python", "Data Structures"]
        proj_name = (p.get("projects") or [{}])[0].get("name") or "your recent project"
        role = (role_title or "Software Engineer").strip()

        if interview_type == "hr":
            qs = [
                f"Tell me about yourself and why you are interested in the {role} role{f' at {company}' if company else ''}.",
                "Describe a challenging situation where you worked with a team to solve a problem.",
                "What is one technical area you are actively improving right now, and how?",
            ]
        elif interview_type == "project":
            qs = [
                f"Walk me through the architecture of {proj_name} and why you chose its tech stack.",
                f"What was the hardest bug or bottleneck in {proj_name}, and how did you debug it?",
                f"If usage of {proj_name} grew 10x tomorrow, what would you redesign first?",
            ]
        else:
            qs = [
                f"Explain a core concept in {skills[0]} and share how you applied it in a real project.",
                f"How do you approach debugging and validating correctness when writing {skills[min(1, len(skills)-1)]} code?",
                f"Design a simple API or workflow suitable for a {role} role using your strongest tools ({', '.join(skills)}).",
            ]
        return [
            {"index": i + 1, "question": q, "focus": interview_type}
            for i, q in enumerate(qs)
        ]

    @staticmethod
    def evaluate_and_save(role_title, company, experience_level, interview_type, qa_pairs, user_id=None):
        init_db()
        evaluations = []
        total = 0.0
        for item in (qa_pairs or []):
            q = str(item.get("question") or "").strip()
            a = str(item.get("answer") or "").strip()
            wc = len(a.split())
            has_example = bool(re.search(r"\b(built|used|implemented|tested|because|for example|result|improved|reduced)\b", a, re.I))
            relevance = min(10, 4 + (3 if wc >= 25 else (1 if wc >= 10 else 0)) + (3 if has_example else 0))
            clarity = min(10, 4 + (4 if 20 <= wc <= 180 else (2 if wc >= 8 else 0)) + (2 if "." in a else 0))
            score = round(((relevance + clarity) / 20) * 100)
            total += score
            evaluations.append({
                "question": q,
                "word_count": wc,
                "score": score,
                "feedback": (
                    "Strong structured answer with concrete context." if score >= 80
                    else "Add a specific example, technical trade-off, and measurable outcome to strengthen your answer."
                ),
            })

        overall = round(total / max(1, len(evaluations))) if evaluations else 0
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO interview_sessions (
                    user_id, role_title, company, experience_level, interview_type,
                    questions_json, evaluation_json, overall_score, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, role_title or "Software Engineer", company or "", experience_level, interview_type, json.dumps(qa_pairs), json.dumps(evaluations), overall, now),
            )
            conn.commit()
            sid = cur.lastrowid
        return {
            "session_id": sid,
            "overall_score": overall,
            "evaluations": evaluations,
            "disclaimer": "Practice feedback only — never a prediction of actual hiring outcomes.",
        }
