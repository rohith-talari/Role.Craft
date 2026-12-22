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
from services.ai_provider_service import AIProviderService
from services.candidate_profile_service import CandidateProfileService
from services.jd_parsing_service import JDParsingService
from services.prompts import SAFETY_PREAMBLE, _wrap_untrusted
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

        recruiter_findings = [
            f"Summary length is {summary_wc} words ({'clear & scannable' if 20 <= summary_wc <= 90 else 'tighten to 20–90 words'}).",
            f"Target headline: {p.get('title') or 'Missing — add a clear role headline'}.",
            f"Contact info visible: {'Yes' if p.get('email') and p.get('phone') else 'Incomplete'}.",
        ]
        tech_findings = [
            f"{proj_cnt} project(s) listed showing hands-on implementation.",
            f"{skill_cnt} technical/soft skills declared.",
            "Quantified engineering impact present." if re.search(r"\b\d+(?:%|\+|k|x)\b", parsed["raw_text"], re.I) else "Add measurable engineering outcomes where truthfully known.",
        ]
        ats_findings = [
            f"Detected {len(parsed.get('detected_headings', []))} standard sections.",
            f"Reading order: {'Linear single-column' if not parsed['meta']['two_column_detected'] else 'Two-column detected — consider Executive ATS layout'}.",
            f"Critical issues: {len(ats_val['critical_errors'])}.",
        ]
        mode = "deterministic"
        if AIProviderService.status()["configured"]:
            ai_data, meta = AIProviderService.complete_json(
                f"{SAFETY_PREAMBLE}\nSimulate 3 encouraging, realistic resume reviews: Recruiter, Technical Interviewer, and ATS Parser. "
                "Ground every point in the candidate's actual resume. Return JSON: "
                "{\"recruiter_findings\": string[], \"technical_findings\": string[], \"ats_findings\": string[]}.",
                f"RESUME_PROFILE: {json.dumps(p)[:3500]}\n" + (_wrap_untrusted(jd_text, limit=1800) if jd_text else ""),
                validator=lambda d: isinstance(d.get("recruiter_findings"), list) and isinstance(d.get("technical_findings"), list),
                endpoint="/api/recruiter-simulate",
                timeout=22,
            )
            if ai_data and meta.get("used_ai"):
                rf = [str(x).strip() for x in (ai_data.get("recruiter_findings") or []) if str(x).strip()]
                tf = [str(x).strip() for x in (ai_data.get("technical_findings") or []) if str(x).strip()]
                af = [str(x).strip() for x in (ai_data.get("ats_findings") or []) if str(x).strip()]
                if rf:
                    recruiter_findings = rf[:4]
                if tf:
                    tech_findings = tf[:4]
                if af:
                    ats_findings = af[:4]
                mode = f"ai:{meta['provider']}"

        return {
            "mode": mode,
            "recruiter": {
                "score": recruiter_score,
                "focus": "First impression, clarity, summary, organization",
                "findings": recruiter_findings,
            },
            "technical_interviewer": {
                "score": tech_score,
                "focus": "Technical depth, project implementation, problem solving",
                "findings": tech_findings,
            },
            "ats_parser": {
                "score": ats_val["score"],
                "focus": "Readability, section identification, reading order, formatting",
                "findings": ats_findings,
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
        mode = "deterministic"
        if AIProviderService.status()["configured"]:
            ai_data, meta = AIProviderService.complete_json(
                f"{SAFETY_PREAMBLE}\nWrite an optimistic, compelling, copy-ready LinkedIn headline (<=200 chars) and About section (<=700 chars) "
                "using ONLY verified candidate facts. Return JSON: {\"headline\": string, \"about\": string}.",
                f"TARGET_ROLE: {role}\nVERIFIED_PROFILE: {json.dumps(p)[:3200]}",
                validator=lambda d: isinstance(d.get("headline"), str) and isinstance(d.get("about"), str) and len(d["about"].strip()) >= 20,
                endpoint="/api/linkedin-optimize",
                timeout=20,
            )
            if ai_data and meta.get("used_ai"):
                headline = ai_data["headline"].strip()[:220] or headline
                about = ai_data["about"].strip()[:900] or about
                mode = f"ai:{meta['provider']}"

        return {
            "headline": headline[:220],
            "about": about,
            "skills_to_pin": top_skills,
            "featured_items": featured[:4],
            "certifications": [c.strip() for c in (p.get("certifications") or "").splitlines() if c.strip()][:5],
            "completeness_score": completeness,
            "mode": mode,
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
        mode = "deterministic"
        if AIProviderService.status()["configured"]:
            ai_data, meta = AIProviderService.complete_json(
                f"{SAFETY_PREAMBLE}\nGive 3-4 encouraging, practical GitHub portfolio recommendations based ONLY on this public metadata. "
                "Never interpret low activity as lack of skill. Return JSON: {\"recommendations\": string[]}.",
                json.dumps({"bio": user.get("bio"), "public_repos": user.get("public_repos"), "languages": languages, "top_repos": top_repos}),
                validator=lambda d: isinstance(d.get("recommendations"), list) and len(d["recommendations"]) >= 1,
                endpoint="/api/github-analyze",
                timeout=18,
            )
            if ai_data and meta.get("used_ai"):
                ai_recs = [str(x).strip() for x in ai_data["recommendations"] if str(x).strip()]
                if ai_recs:
                    recs = ai_recs[:5]
                    mode = f"ai:{meta['provider']}"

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
            "mode": mode,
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

        mode = "deterministic"
        if match["missing_skills"] and AIProviderService.status()["configured"]:
            ai_data, meta = AIProviderService.complete_json(
                f"{SAFETY_PREAMBLE}\nBuild an encouraging, structured learning roadmap for the missing skills below. "
                "Return JSON: {\"roadmap\": [{\"skill\",\"priority\",\"why\",\"proficiency\",\"topics\",\"suggested_project\",\"effort\",\"resources\"}]}.",
                f"TARGET_ROLE: {parsed_jd.get('job_title', target_role)}\n"
                f"EXISTING_SKILLS: {json.dumps(match['exact_matches'])}\n"
                f"MISSING_SKILLS: {json.dumps(match['missing_skills'][:6])}",
                validator=lambda d: isinstance(d.get("roadmap"), list) and len(d["roadmap"]) >= 1,
                endpoint="/api/career-gap",
                timeout=22,
            )
            if ai_data and meta.get("used_ai"):
                clean_rm = [
                    {
                        "skill": str(it.get("skill") or ""),
                        "priority": str(it.get("priority") or "High-impact growth win"),
                        "why": str(it.get("why") or ""),
                        "proficiency": str(it.get("proficiency") or "Project-ready"),
                        "topics": str(it.get("topics") or ""),
                        "suggested_project": str(it.get("suggested_project") or ""),
                        "effort": str(it.get("effort") or "1-2 weeks"),
                        "resources": str(it.get("resources") or ""),
                    }
                    for it in ai_data["roadmap"][:6]
                    if isinstance(it, dict) and it.get("skill")
                ]
                if clean_rm:
                    roadmap = clean_rm
                    mode = f"ai:{meta['provider']}"

        return {
            "target_role": parsed_jd.get("job_title", target_role),
            "exact_matches": match["exact_matches"],
            "semantic_matches": match["semantic_matches"],
            "missing_skills": match["missing_skills"],
            "readiness_pct": match["match_percentage"],
            "roadmap": roadmap,
            "mode": mode,
        }


ROLE_QUESTION_BANKS = {
    "software engineer": [
        ("DSA", "Easy", "Explain the time and space complexity trade-offs between a hash map, array, and balanced binary search tree. When would you pick each?"),
        ("Algorithms", "Medium", "How would you detect a cycle in a linked list or directed graph, and what edge cases do you test?"),
        ("OOP & Design", "Medium", "Explain composition vs inheritance with a real example from code you wrote or refactored."),
        ("Databases", "Medium", "What is a database index, how does it speed up reads, and when can adding too many indexes hurt performance?"),
        ("Debugging", "Easy", "Walk through your systematic process when a production bug cannot be reproduced easily on your local machine."),
        ("Concurrency", "Hard", "What causes a race condition or deadlock, and what strategies prevent them in multi-threaded or async services?"),
        ("Testing", "Medium", "How do you decide what to cover with unit tests versus integration tests vs end-to-end tests?"),
        ("System Design", "Hard", "Design a URL shortener or rate limiter at a high level: API contract, storage schema, caching, and bottlenecks."),
        ("APIs", "Easy", "Compare REST and GraphQL, or explain HTTP status codes 200, 201, 400, 401, 403, 404, 409, and 500."),
        ("Code Quality", "Medium", "What signals tell you a module needs refactoring, and how do you refactor safely without breaking behavior?"),
    ],
    "full stack developer": [
        ("Frontend", "Easy", "How does browser rendering work (DOM, CSSOM, layout, paint), and what hurts page responsiveness most?"),
        ("React / State", "Medium", "How do you decide between local component state, lifted state, Context, and server-state caching?"),
        ("Backend", "Medium", "Walk through the full lifecycle of an HTTP request from a browser form click to a database commit and UI update."),
        ("Auth & Security", "Medium", "Compare session cookies vs JWTs. How do you defend against XSS, CSRF, and SQL injection?"),
        ("Database", "Medium", "How would you design a schema for users, workspaces, and role-based permissions with clean foreign keys and indexes?"),
        ("Performance", "Hard", "A full-stack dashboard loads slowly in production. How do you profile both frontend bundle/rendering and backend SQL queries?"),
        ("APIs", "Easy", "How do you handle validation, pagination, and consistent error formats across frontend and backend?"),
        ("Deployment", "Medium", "Explain CORS, environment variables, and how you separate development, staging, and production configs."),
        ("Accessibility", "Easy", "What key accessibility checks do you run on forms, modals, and keyboard navigation?"),
        ("System Design", "Hard", "Design a collaborative task board with real-time updates and optimistic UI rollback on server errors."),
    ],
    "backend engineer": [
        ("API Design", "Easy", "How do you design idempotent POST/PUT endpoints so client retries never create duplicate records or charges?"),
        ("Databases", "Medium", "Explain ACID transactions and isolation levels. Give a concrete scenario where a race condition breaks naive read-then-write logic."),
        ("Caching", "Medium", "What caching strategies exist (cache-aside, write-through, TTL), and how do you prevent stale data or cache stampedes?"),
        ("Queues & Async", "Hard", "When would you move work off the request thread into a background queue, and how do you handle retries and dead-letter queues?"),
        ("SQL Tuning", "Medium", "A query taking 20ms in dev now takes 4 seconds in production. How do you diagnose it using EXPLAIN plans and indexes?"),
        ("Security", "Medium", "How do you implement secure password hashing, rate limiting, webhook signature verification, and secret rotation?"),
        ("Scalability", "Hard", "Design a notification service handling email and webhooks reliably under traffic spikes."),
        ("Observability", "Medium", "What structured logs, metrics, and health checks make a backend service easy to debug during an outage?"),
        ("Protocols", "Easy", "Compare HTTP/1.1, HTTP/2, WebSockets, and Server-Sent Events (SSE) with real use cases."),
        ("Error Handling", "Easy", "How do you structure retries, timeouts, and circuit breakers when calling flaky third-party APIs?"),
    ],
    "frontend developer": [
        ("JavaScript", "Easy", "Explain closures, hoisting, and the JavaScript event loop (microtasks vs macrotasks) with an example."),
        ("React", "Medium", "Why do unnecessary re-renders happen in React, and when should you actually use memo, useMemo, or useCallback?"),
        ("CSS & Layout", "Easy", "Compare CSS Grid and Flexbox. How do you build responsive layouts that avoid horizontal overflow on mobile?"),
        ("Performance", "Medium", "How do you diagnose and improve Core Web Vitals — especially LCP, CLS, and INP?"),
        ("Forms & UX", "Easy", "How do you handle accessible form validation, loading states, error recovery, and optimistic updates?"),
        ("Browser Security", "Medium", "How does XSS happen in modern SPAs, and how do Content Security Policy and safe DOM APIs prevent it?"),
        ("State Management", "Medium", "How do you avoid stale closures, race conditions in async search inputs, and double form submissions?"),
        ("TypeScript", "Medium", "Explain discriminated unions, generics, and `unknown` vs `any` in TypeScript."),
        ("Testing", "Easy", "How do you structure component tests versus integration tests so they test user behavior instead of implementation details?"),
        ("Architecture", "Hard", "Design a reusable, themeable design system supporting light/dark modes, keyboard navigation, and mobile touch targets."),
    ],
    "ai/ml engineer": [
        ("ML Fundamentals", "Easy", "Explain the bias-variance trade-off, overfitting vs underfitting, and how you diagnose each from learning curves."),
        ("Evaluation", "Medium", "When would you choose Precision, Recall, F1, PR-AUC, or ROC-AUC — especially on heavily imbalanced datasets?"),
        ("Data & Leakage", "Medium", "What is data leakage? Give three subtle ways it sneaks into feature engineering or train/test splits."),
        ("Deep Learning", "Medium", "Explain backpropagation, vanishing/exploding gradients, and practical fixes (normalization, residual connections, clipping)."),
        ("LLMs & RAG", "Hard", "Walk through a production RAG pipeline: chunking, embeddings, hybrid search, reranking, grounding checks, and evaluation."),
        ("Prompt Security", "Medium", "How do you defend an LLM-powered application against prompt injection and hallucinated outputs?"),
        ("Deployment / MLOps", "Hard", "How do you serve a model with low latency, track data/model drift in production, and roll back a bad release?"),
        ("Statistics", "Easy", "Explain regularization (L1 vs L2), cross-validation, and why scaling features matters for some models but not trees."),
        ("Experimentation", "Medium", "How do you design an offline evaluation and A/B test before replacing a baseline model in production?"),
        ("Optimization", "Hard", "Compare fine-tuning, LoRA/PEFT, and prompt engineering — how do you pick based on cost, latency, and data volume?"),
    ],
    "data analyst": [
        ("SQL", "Easy", "Explain the difference between INNER JOIN, LEFT JOIN, GROUP BY, HAVING, and WHERE with a business example."),
        ("Window Functions", "Medium", "Write or describe how to find the top 3 products per category or month-over-month retention using SQL window functions."),
        ("Data Cleaning", "Easy", "How do you handle missing values, duplicate rows, inconsistent dates, and extreme outliers before reporting metrics?"),
        ("Statistics", "Medium", "Explain p-value, confidence intervals, correlation vs causation, and Simpson's paradox in plain English."),
        ("Business Metrics", "Medium", "A key KPI dropped 15% week-over-week. Walk through your structured investigation checklist before presenting findings."),
        ("Visualization", "Easy", "How do you choose the right chart type for trends, comparisons, distributions, and compositions — and avoid misleading axes?"),
        ("A/B Testing", "Hard", "How do you define sample size, guardrail metrics, and check whether an A/B test result is genuinely trustworthy?"),
        ("BI & Dashboards", "Medium", "How do you design an executive dashboard so stakeholders can act within 30 seconds of opening it?"),
        ("Python / Pandas", "Easy", "How would you detect anomalies or reshape wide/long datasets efficiently in Pandas or Excel?"),
        ("Communication", "Medium", "Tell me how you'd explain a nuanced statistical caveat to a non-technical manager who wants a yes/no answer."),
    ],
    "data scientist": [
        ("Modeling", "Easy", "Compare linear/logistic regression, random forests, and gradient boosted trees (XGBoost/LightGBM). When does each win?"),
        ("Probability", "Medium", "Explain Bayes' theorem with a practical false-positive example (e.g. fraud or medical screening)."),
        ("Experimentation", "Hard", "How do you handle network effects, novelty effects, and multiple testing when running online experiments?"),
        ("Feature Engineering", "Medium", "How do you encode high-cardinality categorical variables and handle temporal features without leaking future data?"),
        ("Metrics", "Medium", "How do you translate a model metric (like RMSE or AUC) into actual business impact or dollar value?"),
        ("Causal Inference", "Hard", "When you cannot run a randomized A/B test, what observational methods (e.g. diff-in-diff, propensity matching) can help?"),
        ("SQL & Python", "Easy", "How do you optimize slow Pandas or SQL feature-extraction pipelines for millions of rows?"),
        ("Diagnostics", "Medium", "Your model's accuracy is 94% offline but performs poorly in production. What are your top hypotheses?"),
        ("Deployment", "Medium", "How do you monitor prediction calibration, feature drift, and schedule safe retraining?"),
        ("Communication", "Easy", "Describe a modeling project where the simplest baseline beat or nearly matched a complex model."),
    ],
    "python developer": [
        ("Python Core", "Easy", "Explain lists vs tuples vs sets vs dicts, and when mutability or hashing causes subtle bugs."),
        ("Generators & Memory", "Medium", "Compare list comprehensions with generators (`yield`). How do you process a 10 GB file in limited RAM?"),
        ("Decorators & Context", "Medium", "How do decorators and context managers (`with` statements) work under the hood, and where do you use them?"),
        ("Concurrency", "Hard", "Explain Python's GIL and when to pick `asyncio`, `threading`, or `multiprocessing`."),
        ("OOP & Typing", "Easy", "What are dataclasses, type hints, and dunder methods (`__repr__`, `__eq__`, `__enter__`)?"),
        ("Web & APIs", "Medium", "Compare Flask, FastAPI, and Django — how do you structure a clean service layer, validation, and migrations?"),
        ("Testing", "Easy", "How do you use pytest fixtures, parametrization, and mocking to isolate external APIs and databases?"),
        ("Databases", "Medium", "How do you prevent SQL injection, N+1 queries, and leaked DB connections in Python web apps?"),
        ("Packaging & Tooling", "Easy", "Explain virtual environments, dependency pinning, linting/formatting, and debugging memory or slow loops."),
        ("Performance", "Hard", "How do you profile a slow Python endpoint (`cProfile`, tracing, DB timings) and speed up hot paths?"),
    ],
    "devops / cloud engineer": [
        ("Containers", "Easy", "Explain Docker layers, multi-stage builds, and how to shrink image sizes and avoid running as root."),
        ("CI/CD", "Medium", "Walk through a safe CI/CD pipeline: linting, tests, security scans, staging deploy, canary/blue-green rollout, and rollback."),
        ("Kubernetes", "Hard", "Explain Pods, Deployments, Services, Ingress, liveness vs readiness probes, and how you debug a CrashLoopBackOff."),
        ("Cloud & IAM", "Medium", "What does least-privilege IAM look like? How do you manage secrets safely across CI, staging, and production?"),
        ("Networking", "Medium", "Trace what happens when a user hits `https://app.example.com`: DNS, TLS, load balancer, reverse proxy, and container port."),
        ("Observability", "Medium", "Compare logs, metrics, and distributed traces. How do you design alerts that catch outages without alert fatigue?"),
        ("IaC", "Easy", "What is Terraform state, why does drift happen, and how do teams prevent conflicting applies?"),
        ("Reliability", "Hard", "Define SLI, SLO, SLA, and error budgets. How do you run a blameless post-mortem after a major outage?"),
        ("Linux", "Easy", "A Linux server is unresponsive or out of disk/memory. Which commands do you run first to triage it?"),
        ("Security", "Medium", "How do you secure container registries, patch base images, and isolate public vs private subnets?"),
    ],
    "mobile app developer": [
        ("Lifecycle", "Easy", "Explain app and screen lifecycle states (foreground, background, killed) and how you preserve unsaved user state."),
        ("Performance", "Medium", "How do you prevent UI jank, slow list scrolling, excessive re-renders, and memory leaks on mobile devices?"),
        ("Offline & Sync", "Medium", "How would you design offline-first caching, optimistic writes, and conflict resolution on flaky mobile networks?"),
        ("Networking & Auth", "Easy", "How do you securely store auth tokens (Keychain/Keystore), handle token refresh, and avoid exposing secrets in app bundles?"),
        ("Platform UX", "Easy", "What key differences matter between iOS and Android UX (safe areas, back gestures, permissions, keyboard handling)?"),
        ("Testing & Releases", "Medium", "How do you manage crash reporting, staged rollouts, feature flags, and backward-compatible API versioning?"),
        ("Architecture", "Medium", "Compare MVVM / clean layered architecture vs putting network calls directly inside UI widgets or screens."),
        ("Push & Background", "Hard", "How do background tasks and push notifications behave under OS battery restrictions?"),
        ("Accessibility", "Easy", "What mobile accessibility checks do you run (VoiceOver/TalkBack labels, tap targets, Dynamic Type)?"),
    ],
    "qa / automation engineer": [
        ("Test Strategy", "Easy", "Explain the testing pyramid and how you decide what to automate vs test manually."),
        ("API Testing", "Medium", "What positive, negative, boundary, auth, and idempotency cases do you test on a payment or login REST API?"),
        ("Flaky Tests", "Medium", "What causes flaky end-to-end UI tests, and how do you eliminate sleep calls and brittle selectors?"),
        ("CI Integration", "Easy", "How do you keep an automated test suite fast in CI while still catching critical regressions before release?"),
        ("Bug Reporting", "Easy", "What makes a bug report immediately actionable for engineers (repro steps, logs, expected vs actual, impact)?"),
        ("Performance Testing", "Hard", "How do you design load, stress, and soak tests to find bottlenecks before a high-traffic launch?"),
        ("Security Basics", "Medium", "Which OWASP checks (broken access control, injection, CSRF, missing rate limits) belong in QA test plans?"),
        ("Edge Cases", "Medium", "Test a resume upload feature end-to-end: list 8 edge cases across file types, sizes, corruption, permissions, and storage."),
    ],
    "cybersecurity analyst": [
        ("OWASP Top 10", "Easy", "Explain SQL injection, XSS, CSRF, and broken access control (IDOR) — and how to fix each properly."),
        ("Auth & Sessions", "Medium", "What makes an authentication flow secure (password hashing, MFA, cookie flags, session expiry, lockout/rate limiting)?"),
        ("Incident Response", "Medium", "Walk through the incident response lifecycle when you detect suspicious unauthorized API access."),
        ("Cryptography", "Medium", "Compare symmetric encryption, asymmetric encryption, hashing, and HMAC signing — give one real use case for each."),
        ("Networking", "Easy", "How do TLS, firewalls, WAFs, and network segmentation reduce blast radius?"),
        ("Cloud Security", "Hard", "List the top cloud misconfigurations you audit first (public storage buckets, overly broad IAM, exposed secrets, unlogged endpoints)."),
        ("Logging & Detection", "Medium", "What events should be logged — and what sensitive fields must NEVER be logged — for security auditing?"),
        ("Vulnerability Triage", "Easy", "How do you prioritize CVEs and findings when engineering can only patch 3 issues this sprint?"),
    ],
}

PROJECT_QUESTION_BANK = [
    ("Architecture", "Medium", "Walk me through the architecture of {proj} from user input to storage and explain why you chose its stack."),
    ("Problem Solving", "Medium", "What was the hardest bug or technical bottleneck in {proj}, and how did you diagnose and fix it?"),
    ("Trade-offs", "Medium", "Name two technical trade-offs you made in {proj} and what you would change if starting over today."),
    ("Scalability", "Hard", "If usage of {proj} grew 10x tomorrow, which component breaks first and how would you redesign it?"),
    ("Testing & Reliability", "Easy", "How did you test {proj} and verify edge cases, invalid inputs, or failures from external services?"),
    ("Security & Privacy", "Medium", "What security or privacy risks exist in {proj} (auth, input sanitization, secrets, uploads), and how did you mitigate them?"),
    ("Ownership & Impact", "Easy", "What specific part of {proj} did you personally own end-to-end, and how did you measure whether it succeeded?"),
    ("Data Modeling", "Medium", "How did you model the core data structures or database schema in {proj}, and why does it fit your queries?"),
]

HR_QUESTION_BANK = [
    ("Introduction", "Easy", "Tell me about yourself and why you are specifically interested in the {role} role{company_clause}."),
    ("Teamwork", "Easy", "Describe a time you collaborated closely with someone whose working style or opinion differed from yours. How did you align?"),
    ("Ownership", "Medium", "Tell me about a mistake, missed deadline, or unexpected failure. What happened and what did you change afterwards?"),
    ("Prioritization", "Medium", "Describe a week where you had competing deadlines or ambiguous requirements. How did you decide what to tackle first?"),
    ("Growth", "Easy", "What is one technical or professional skill you are actively improving right now, and what concrete progress have you made?"),
    ("Conflict", "Medium", "Give an example of receiving tough feedback or pushing back respectfully on a technical decision."),
    ("Impact", "Easy", "What project or achievement are you most proud of, and why did it matter?"),
    ("Role Fit", "Easy", "What kind of engineering team environment, feedback loop, and mentorship help you do your best work?"),
    ("Motivation", "Medium", "Where do you want to grow over the next 1–2 years as a {role}{company_clause}?"),
]

PREP_TIPS = {
    "DSA": "State brute force first, analyze O(time)/O(space), then optimize and walk through edge cases (empty, duplicates, single node).",
    "Algorithms": "Clarify constraints before coding, explain the invariant clearly, and trace one small example step-by-step.",
    "System Design": "Clarify requirements & scale, sketch API + data model + read/write paths, then call out bottlenecks and failure modes.",
    "Databases": "Connect theory to query plans, write amplification, locking, or real indexing trade-offs.",
    "SQL": "Talk through row grain, NULL handling, duplicates, and performance on large tables.",
    "Window Functions": "Contrast GROUP BY (collapses rows) vs OVER (PARTITION BY ... ORDER BY ...) and mention tie-breaking (ROW_NUMBER vs RANK).",
    "Auth & Security": "Focus on least privilege, server-side verification, secret hygiene, and defense in depth.",
    "ML Fundamentals": "Pair intuition with how you actually detect the issue on train vs validation splits and which knob you tune first.",
    "LLMs & RAG": "Highlight grounding/evaluation, latency/cost trade-offs, and handling bad retrievals or prompt injection.",
    "Architecture": "Draw a clear flow (client → server → DB/storage → response) and justify decisions with constraints.",
    "Scalability": "Identify the single biggest bottleneck (DB locks, CPU, network, memory) before proposing caching, sharding, or queues.",
    "Problem Solving": "Use Situation → Investigation → Root Cause → Fix → Prevention (tests/monitoring).",
    "default_hr": "Use STAR (Situation, Task, Action, Result): keep context brief, highlight YOUR specific actions, and end with a concrete outcome/lesson.",
    "default_tech": "Define the concept concisely, give a real project example, and mention at least one practical trade-off or edge case.",
}

ROLE_ALIASES = [
    (("full stack", "fullstack", "mern", "mean", "full-stack"), "full stack developer"),
    (("backend", "back end", "back-end", "api engineer", "server"), "backend engineer"),
    (("frontend", "front end", "front-end", "react", "angular", "vue", "ui engineer"), "frontend developer"),
    (("ai", "ml", "machine learning", "deep learning", "llm", "genai", "nlp", "computer vision"), "ai/ml engineer"),
    (("data scientist", "applied scientist", "research scientist"), "data scientist"),
    (("data analyst", "business analyst", "bi analyst", "analytics", "power bi", "tableau"), "data analyst"),
    (("python", "django", "flask", "fastapi"), "python developer"),
    (("devops", "sre", "cloud", "platform engineer", "kubernetes", "infrastructure"), "devops / cloud engineer"),
    (("mobile", "android", "ios", "flutter", "react native", "swift", "kotlin"), "mobile app developer"),
    (("qa", "sdet", "test engineer", "automation engineer", "quality assurance"), "qa / automation engineer"),
    (("security", "cyber", "appsec", "soc", "infosec", "penetration"), "cybersecurity analyst"),
    (("software", "sde", "swe", "developer", "programmer", "engineer"), "software engineer"),
]


def _resolve_role_key(role_title):
    low = (role_title or "").strip().lower()
    if low in ROLE_QUESTION_BANKS:
        return low
    for keywords, key in ROLE_ALIASES:
        if any(kw in low for kw in keywords):
            return key
    return "software engineer"


def _filter_by_level(items, level):
    """Prioritize questions suited to the selected experience level."""
    lvl = (level or "fresher").lower()
    if lvl == "fresher":
        order = {"Easy": 0, "Medium": 1, "Hard": 2}
    elif lvl == "mid":
        order = {"Hard": 0, "Medium": 1, "Easy": 2}
    else:
        order = {"Medium": 0, "Easy": 1, "Hard": 2}
    return sorted(items, key=lambda t: order.get(t[1], 1))


class InterviewSimulatorService:
    """Generates rich role/level/JD-grounded interview questions and evaluates candidate answers."""

    @staticmethod
    def generate_questions(role_title, company="", experience_level="fresher", interview_type="technical", profile=None, jd_text="", count=8):
        p = CandidateProfileService.normalize_profile(profile or {})
        skills = [s for s in (p.get("skills") or []) if s][:4]
        proj_names = [pr.get("name").strip() for pr in (p.get("projects") or []) if (pr.get("name") or "").strip()]
        proj_name = proj_names[0] if proj_names else "your strongest project"
        role = (role_title or "Software Engineer").strip()
        company_clean = (company or "").strip()
        company_clause = f" at {company_clean}" if company_clean else ""
        role_key = _resolve_role_key(role)
        target_count = max(3, min(15, int(count or 8)))
        itype = (interview_type or "technical").lower()

        jd_skills = []
        if jd_text and len(jd_text.strip()) >= 20:
            parsed_jd = JDParsingService.parse(jd_text, use_ai=False)
            jd_skills = (parsed_jd.get("mandatory_skills") or parsed_jd.get("technical_skills") or [])[:4]

        tech_bank = _filter_by_level(list(ROLE_QUESTION_BANKS.get(role_key, ROLE_QUESTION_BANKS["software engineer"])), experience_level)
        proj_bank = _filter_by_level(list(PROJECT_QUESTION_BANK), experience_level)
        hr_bank = _filter_by_level(list(HR_QUESTION_BANK), experience_level)

        selected = []

        def _add(focus, difficulty, text, tip_override=None):
            if any(x["question"].lower() == text.lower() for x in selected):
                return
            tip = tip_override or PREP_TIPS.get(focus) or (PREP_TIPS["default_hr"] if focus in ("Introduction", "Teamwork", "Ownership", "Prioritization", "Growth", "Conflict", "Impact", "Role Fit", "Motivation") else PREP_TIPS["default_tech"])
            selected.append({
                "index": len(selected) + 1,
                "question": text,
                "focus": focus,
                "difficulty": difficulty,
                "prep_tip": tip,
                "role_track": role_key.title(),
            })

        # Add personalized JD / profile questions first when relevant
        if itype in ("technical", "mixed"):
            if jd_skills:
                _add(
                    "JD Focus",
                    "Medium",
                    f"This {role} JD highlights {', '.join(jd_skills[:2])}. Describe how you have applied them (or would quickly ramp up on them) in a production workflow.",
                    "Anchor your answer in real experience you actually have, and be transparent where you're still learning.",
                )
            if skills:
                _add(
                    skills[0],
                    "Easy" if experience_level == "fresher" else "Medium",
                    f"Explain a core concept or common pitfall in {skills[0]} and share how you applied it in a real {role} task or project.",
                )

        if itype == "hr":
            for focus, diff, tpl in hr_bank:
                _add(focus, diff, tpl.format(role=role, company_clause=company_clause))
                if len(selected) >= target_count:
                    break
        elif itype == "project":
            for i, (focus, diff, tpl) in enumerate(proj_bank):
                use_proj = proj_names[i % len(proj_names)] if proj_names else proj_name
                _add(focus, diff, tpl.format(proj=use_proj))
                if len(selected) >= target_count:
                    break
            # Fill remaining with role-specific technical questions if user asks for > 8
            for focus, diff, q in tech_bank:
                if len(selected) >= target_count:
                    break
                _add(focus, diff, q)
        elif itype == "mixed":
            t_i = p_i = h_i = 0
            while len(selected) < target_count and (t_i < len(tech_bank) or p_i < len(proj_bank) or h_i < len(hr_bank)):
                if t_i < len(tech_bank) and len(selected) < target_count:
                    f, d, q = tech_bank[t_i]
                    _add(f, d, q)
                    t_i += 1
                if p_i < len(proj_bank) and len(selected) < target_count:
                    f, d, tpl = proj_bank[p_i]
                    use_proj = proj_names[p_i % len(proj_names)] if proj_names else proj_name
                    _add(f, d, tpl.format(proj=use_proj))
                    p_i += 1
                if h_i < len(hr_bank) and len(selected) < target_count:
                    f, d, tpl = hr_bank[h_i]
                    _add(f, d, tpl.format(role=role, company_clause=company_clause))
                    h_i += 1
        else:
            for focus, diff, q in tech_bank:
                _add(focus, diff, q)
                if len(selected) >= target_count:
                    break
            # Fill with project questions if user requests more than role bank has
            for i, (focus, diff, tpl) in enumerate(proj_bank):
                if len(selected) >= target_count:
                    break
                use_proj = proj_names[i % len(proj_names)] if proj_names else proj_name
                _add(focus, diff, tpl.format(proj=use_proj))

        # Optional live Gemini personalized question generator grounded in profile + JD
        if AIProviderService.status()["configured"]:
            ai_data, meta = AIProviderService.complete_json(
                f"{SAFETY_PREAMBLE}\nGenerate {target_count} realistic, role-specific interview questions tailored to the candidate's "
                "real skills/projects and target role. Return JSON: "
                "{\"questions\": [{\"question\": string, \"focus\": string, \"difficulty\": \"Easy\"|\"Medium\"|\"Hard\", \"prep_tip\": string}]}.",
                f"ROLE: {role}\nCOMPANY: {company}\nLEVEL: {experience_level}\nTYPE: {itype}\n"
                f"VERIFIED_SKILLS: {json.dumps(skills[:12])}\nPROJECTS: {json.dumps(proj_names[:5])}\n"
                + (f"JD_EXCERPT:\n{_wrap_untrusted(jd_text, limit=1800)}" if jd_text else ""),
                validator=lambda d: isinstance(d.get("questions"), list) and len(d["questions"]) >= 3,
                endpoint="/api/interview/questions",
                timeout=22,
            )
            if ai_data and meta.get("used_ai"):
                ai_qs = []
                for idx, item in enumerate(ai_data["questions"][:target_count], start=1):
                    if not isinstance(item, dict) or not str(item.get("question") or "").strip():
                        continue
                    ai_qs.append({
                        "index": idx,
                        "question": str(item["question"]).strip(),
                        "focus": str(item.get("focus") or role_key.title()).strip(),
                        "difficulty": str(item.get("difficulty") or "Medium").strip(),
                        "prep_tip": str(item.get("prep_tip") or PREP_TIPS["default_tech"]).strip(),
                        "role_track": f"{role_key.title()} (AI)",
                    })
                if len(ai_qs) >= 3:
                    return ai_qs

        return selected[:target_count]

    @staticmethod
    def evaluate_and_save(role_title, company, experience_level, interview_type, qa_pairs, user_id=None):
        init_db()
        evaluations = []
        total = 0.0
        for item in (qa_pairs or []):
            q = str(item.get("question") or "").strip()
            a = str(item.get("answer") or "").strip()
            wc = len(a.split())
            if wc == 0:
                evaluations.append({
                    "question": q,
                    "word_count": 0,
                    "score": 0,
                    "feedback": "No answer entered yet — aim for 40–120 words with a concrete example and outcome.",
                })
                continue
            q_terms = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9+#]{2,}", q) if w.lower() not in {"what", "how", "why", "when", "with", "your", "that", "this", "from", "have", "would", "explain", "describe", "compare", "tell", "about", "real", "using", "which"}}
            a_low = a.lower()
            overlap = sum(1 for t in q_terms if t in a_low)
            has_example = bool(re.search(r"\b(built|used|implemented|designed|tested|debugged|because|for example|trade-off|tradeoff|result|improved|reduced|measured|learned|metric|latency)\b", a_low))
            has_structure = bool(re.search(r"\b(first|second|then|finally|situation|task|action|result|because|therefore)\b", a_low)) or a.count(".") >= 2
            relevance = min(10, 3 + min(4, overlap * 2) + (3 if has_example else 0))
            clarity = min(10, 3 + (4 if 25 <= wc <= 200 else (2 if wc >= 10 else 0)) + (3 if has_structure else 1))
            score = round(((relevance + clarity) / 20) * 100)
            total += score

            tips = []
            if wc < 25:
                tips.append("Expand slightly with concrete details (target 40–120 words).")
            if not has_example:
                tips.append("Add a specific project/real-world example or trade-off.")
            if overlap == 0 and q_terms:
                tips.append("Address the specific technical terms asked in the question.")
            feedback = (
                "Strong structured answer covering key concepts and concrete context."
                if score >= 80 and not tips
                else " ".join(tips) or "Solid start — add a specific outcome or edge case to push this higher."
            )
            evaluations.append({
                "question": q,
                "word_count": wc,
                "score": score,
                "feedback": feedback,
            })

        overall = round(total / max(1, len(evaluations))) if evaluations else 0
        now = datetime.now(timezone.utc).isoformat()
        # Optional live Gemini answer evaluation (warmer, deeper, specific technical coaching)
        eval_mode = "deterministic"
        if evaluations and any(e["word_count"] > 0 for e in evaluations) and AIProviderService.status()["configured"]:
            ai_data, meta = AIProviderService.complete_json(
                f"{SAFETY_PREAMBLE}\nEvaluate each candidate interview answer warmly, constructively, and technically. "
                "Celebrate what was right and give 1 concrete tip to level up. Return JSON: "
                "{\"evaluations\": [{\"index\": int, \"score\": int, \"feedback\": string}]}.",
                f"ROLE: {role_title or 'Software Engineer'}\nLEVEL: {experience_level}\nQA_PAIRS: {json.dumps(qa_pairs[:12])}",
                validator=lambda d: isinstance(d.get("evaluations"), list),
                endpoint="/api/interview/evaluate",
                timeout=24,
            )
            if ai_data and meta.get("used_ai"):
                for ev in ai_data["evaluations"]:
                    if not isinstance(ev, dict):
                        continue
                    idx = ev.get("index")
                    if isinstance(idx, int) and 0 <= idx < len(evaluations) and evaluations[idx]["word_count"] > 0:
                        try:
                            sc = max(0, min(100, int(round(float(ev.get("score", evaluations[idx]["score"]))))))
                            evaluations[idx]["score"] = sc
                        except (TypeError, ValueError):
                            pass
                        fb = str(ev.get("feedback") or "").strip()
                        if fb:
                            evaluations[idx]["feedback"] = fb[:320]
                overall = round(sum(e["score"] for e in evaluations) / max(1, len(evaluations)))
                eval_mode = f"ai:{meta['provider']}"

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
            "mode": eval_mode,
            "disclaimer": "Practice feedback only — never a prediction of actual hiring outcomes.",
        }
