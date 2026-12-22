"""
JDParsingService — Parses short or long-form Job Descriptions into structured JSON:
1. job_title
2. company
3. mandatory_qualifications
4. preferred_qualifications
5. technical_skills
6. programming_languages
7. frameworks_libraries
8. databases
9. developer_tools
10. soft_skills
11. educational_requirements
12. experience_requirements
13. responsibilities
14. ats_keywords
Uses deterministic section-aware extraction always, optionally enriched by validated AI.
"""

import re
from services.ai_client import generate_json
from services.prompts import JD_ANALYSIS_SYSTEM, build_jd_analysis_prompt
from services.skill_extraction_service import SkillExtractionService

MAX_JD_LENGTH = 25000

SECTION_PATTERNS = {
    "mandatory": re.compile(
        r"^(?:required|requirements|must[\s-]?haves?|mandatory|minimum qualifications|basic qualifications|what you bring|what we look for|who you are|qualifications|skills required)\b",
        re.IGNORECASE,
    ),
    "preferred": re.compile(
        r"^(?:preferred|nice[\s-]?to[\s-]?haves?|bonus|plus|good[\s-]?to[\s-]?have|desired|optional|additional qualifications)\b",
        re.IGNORECASE,
    ),
    "responsibilities": re.compile(
        r"^(?:responsibilities|what you['’]?ll do|what you will do|key responsibilities|role overview|duties|day[\s-]?to[\s-]?day|your impact)\b",
        re.IGNORECASE,
    ),
    "education": re.compile(
        r"^(?:education|academic|degree requirements)\b",
        re.IGNORECASE,
    ),
}

DEGREE_REGEX = re.compile(
    r"[^\n.;]{0,60}\b(?:b\.?\s?tech|b\.?\s?e\.?|b\.?\s?sc\.?|bachelor['’]?s?|m\.?\s?tech|m\.?\s?sc\.?|master['’]?s?|mba|ph\.?\s?d\.?|computer science|information technology|software engineering|related field)\b[^\n.;]{0,80}",
    re.IGNORECASE,
)

EXP_REGEX = re.compile(
    r"[^\n.;]{0,40}\b(?:\d{1,2}\s*(?:[-–to]+\s*\d{1,2})?\s*\+?\s*years?|entry[\s-]?level|fresher|senior[\s-]?level|internship)\b[^\n.;]{0,80}",
    re.IGNORECASE,
)


def _clean_bullet(line):
    return re.sub(r"^\s*(?:[-•*●▪◦]|\d+[.)])\s*", "", line).strip()


def _dedupe(seq, limit=25):
    seen = set()
    out = []
    for item in seq:
        s = re.sub(r"\s+", " ", str(item)).strip()
        if len(s) < 2:
            continue
        k = s.lower()
        if k not in seen:
            seen.add(k)
            out.append(s)
        if len(out) >= limit:
            break
    return out


def _guess_title_and_company(text):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:12]
    job_title = ""
    company = ""

    for ln in lines:
        low = ln.lower()
        if not job_title:
            m = re.match(r"^(?:job\s*title|role|position)\s*[:\-]\s*(.+)$", ln, re.IGNORECASE)
            if m:
                job_title = m.group(1).strip()[:90]
                continue
        if not company:
            m = re.match(r"^(?:company|organization|employer|about)\s*[:\-]\s*(.+)$", ln, re.IGNORECASE)
            if m:
                company = m.group(1).strip()[:80]
                continue
        if not job_title and not company:
            m = re.search(r"(?:seeking|hiring|looking for)\s+(?:an?|the)\s+([A-Za-z0-9/+.#\- ]{3,55}?)(?:\s+(?:with|experienced|who|to|at|in)\b|[.,]|$)", ln, re.IGNORECASE)
            if m:
                job_title = m.group(1).strip()
        if not company:
            m = re.search(r"\bat\s+([A-Z][A-Za-z0-9&.\- ]{2,40}?)(?:\s+(?:we|is|are|in|to)\b|[.,\n]|$)", ln)
            if m and not low.startswith("at least"):
                company = m.group(1).strip()

    if not job_title and lines:
        first = lines[0]
        if 3 <= len(first) <= 80 and any(w in first.lower() for w in ("engineer", "developer", "analyst", "scientist", "architect", "manager", "designer", "intern", "lead", "specialist")):
            job_title = re.sub(r"\s*[-–|].*$", "", first).strip()

    return job_title, company


def _split_sections(text):
    sections = {"mandatory": [], "preferred": [], "responsibilities": [], "education": [], "general": []}
    current = "general"

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        heading_candidate = line.rstrip(":").strip()
        if len(heading_candidate) <= 55:
            matched_sec = None
            for sec_key, pat in SECTION_PATTERNS.items():
                if pat.match(heading_candidate):
                    matched_sec = sec_key
                    break
            if matched_sec:
                current = matched_sec
                continue
        cleaned = _clean_bullet(line)
        if cleaned:
            sections[current].append(cleaned)

    return sections


class JDParsingService:
    """Converts raw job description text into structured, validated JSON."""

    @staticmethod
    def parse(raw_jd_text, use_ai=True):
        text = (raw_jd_text or "").strip()
        truncated = False
        if len(text) > MAX_JD_LENGTH:
            text = text[:MAX_JD_LENGTH]
            truncated = True

        title_guess, company_guess = _guess_title_and_company(text)
        sections = _split_sections(text)

        grouped_all = SkillExtractionService.extract_structured(text, use_ai=False)
        mandatory_block = "\n".join(sections["mandatory"])
        preferred_block = "\n".join(sections["preferred"])

        mandatory_skills = SkillExtractionService.extract_flat(mandatory_block) if mandatory_block else []
        preferred_skills = SkillExtractionService.extract_flat(preferred_block) if preferred_block else []
        preferred_lower = {s.lower() for s in preferred_skills}

        # Filter soft skills out of technical_skills list
        tech_skills = _dedupe(
            grouped_all["programming_languages"]
            + grouped_all["frameworks_libraries"]
            + grouped_all["databases"]
            + grouped_all["developer_tools"]
            + grouped_all["technical_concepts"],
            limit=50,
        )

        # Infer mandatory qualifications from section bullets or sentences containing requirements
        mandatory_quals = _dedupe(sections["mandatory"], limit=15)
        preferred_quals = _dedupe(sections["preferred"], limit=12)
        if not preferred_quals:
            for ln in text.splitlines():
                if re.search(r"\b(?:nice to have|preferred|plus|bonus|good to have)\b", ln, re.IGNORECASE):
                    preferred_quals.append(_clean_bullet(ln))
            preferred_quals = _dedupe(preferred_quals, limit=10)

        edu_reqs = _dedupe(
            sections["education"] + [m.group(0).strip() for m in DEGREE_REGEX.finditer(text)],
            limit=6,
        )
        exp_reqs = _dedupe([m.group(0).strip() for m in EXP_REGEX.finditer(text)], limit=6)
        responsibilities = _dedupe(sections["responsibilities"], limit=12)

        # ATS keywords combine technical skills (mandatory first) + distinct preferred + core soft skills
        ats_keywords = _dedupe(
            mandatory_skills + tech_skills + grouped_all["soft_skills"][:6],
            limit=40,
        )

        parsed = {
            "job_title": title_guess,
            "company": company_guess,
            "mandatory_qualifications": mandatory_quals,
            "preferred_qualifications": preferred_quals,
            "mandatory_skills": [s for s in mandatory_skills if s.lower() not in preferred_lower]
                if mandatory_skills else [s for s in tech_skills if s.lower() not in preferred_lower],
            "preferred_skill_tags": preferred_skills,
            "technical_skills": tech_skills,
            "programming_languages": grouped_all["programming_languages"],
            "frameworks_libraries": grouped_all["frameworks_libraries"],
            "databases": grouped_all["databases"],
            "developer_tools": grouped_all["developer_tools"],
            "soft_skills": grouped_all["soft_skills"],
            "educational_requirements": edu_reqs,
            "experience_requirements": exp_reqs,
            "responsibilities": responsibilities,
            "ats_keywords": ats_keywords,
            "truncated": truncated,
            "parser_mode": "deterministic",
        }

        if use_ai and len(text) >= 40:
            ai_result, ai_meta = generate_json(
                JD_ANALYSIS_SYSTEM,
                build_jd_analysis_prompt(text),
                validator=lambda d: isinstance(d, dict) and isinstance(d.get("ats_keywords", []), list),
                endpoint="/api/jd/parse",
            )
            if ai_result and ai_meta.get("used_ai"):
                if not parsed["job_title"] and isinstance(ai_result.get("job_title"), str):
                    parsed["job_title"] = ai_result["job_title"].strip()[:90]
                if not parsed["company"] and isinstance(ai_result.get("company"), str):
                    parsed["company"] = ai_result["company"].strip()[:80]
                for key in (
                    "mandatory_qualifications",
                    "preferred_qualifications",
                    "educational_requirements",
                    "experience_requirements",
                    "responsibilities",
                ):
                    vals = ai_result.get(key)
                    if isinstance(vals, list) and vals:
                        parsed[key] = _dedupe(parsed[key] + [str(v) for v in vals], limit=15)
                # Merge AI keywords only if they actually appear in the raw JD (anti-hallucination!)
                text_low = text.lower()
                for key in ("technical_skills", "programming_languages", "frameworks_libraries", "databases", "developer_tools", "soft_skills", "ats_keywords"):
                    vals = ai_result.get(key)
                    if isinstance(vals, list):
                        verified = [str(v).strip() for v in vals if str(v).strip() and str(v).strip().lower() in text_low]
                        parsed[key] = _dedupe(parsed[key] + verified, limit=40)
                parsed["parser_mode"] = f"ai:{ai_meta.get('provider')}"

        return parsed
