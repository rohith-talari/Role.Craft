"""
CandidateProfileService — Single source of truth for the candidate's master profile.
Reads/writes SQLite `master_profile` table and never allows JD-specific optimizations
to overwrite the saved master record.
"""

import json
import re
from datetime import datetime, timezone
from db import get_connection, init_db
from services.skill_extraction_service import SkillExtractionService, parse_skills_list


def _split_lines(text):
    if not text:
        return []
    return [re.sub(r"^\s*[-•*]\s*", "", ln).strip() for ln in str(text).splitlines() if ln.strip()]


def _normalize_items(raw_items, keys):
    if isinstance(raw_items, str):
        try:
            raw_items = json.loads(raw_items)
        except (TypeError, ValueError):
            return []
    if not isinstance(raw_items, list):
        return []
    out = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        row = {k: str(item.get(k, "")).strip() for k in keys}
        if any(row.values()):
            out.append(row)
    return out


class CandidateProfileService:
    """Manages canonical candidate profile persistence and evidence extraction."""

    @staticmethod
    def normalize_profile(payload):
        """Normalize form or JSON payload into the canonical master profile schema."""
        payload = payload or {}
        exp_items = _normalize_items(
            payload.get("experience") if isinstance(payload.get("experience"), list) else payload.get("experience_json"),
            ["role", "company", "location", "dates", "highlights"],
        )
        if not exp_items and isinstance(payload.get("experience"), str) and payload.get("experience").strip():
            exp_items.append({
                "role": "",
                "company": "",
                "location": "",
                "dates": "",
                "highlights": payload["experience"].strip(),
            })

        edu_items = _normalize_items(
            payload.get("education") if isinstance(payload.get("education"), list) else payload.get("education_json"),
            ["degree", "school", "dates", "details"],
        )
        if not edu_items and isinstance(payload.get("education"), str) and payload.get("education").strip():
            edu_items.append({
                "degree": payload["education"].strip(),
                "school": "",
                "dates": "",
                "details": "",
            })

        proj_items = _normalize_items(
            payload.get("projects") if isinstance(payload.get("projects"), list) else payload.get("projects_json"),
            ["name", "tech", "link", "highlights"],
        )
        if not proj_items and isinstance(payload.get("projects"), str) and payload.get("projects").strip():
            proj_items.append({
                "name": "Projects",
                "tech": "",
                "link": "",
                "highlights": payload["projects"].strip(),
            })

        skills_list = parse_skills_list(payload.get("skills", ""))

        return {
            "template": str(payload.get("template") or "neubrutalist").strip(),
            "accent": str(payload.get("accent") or "yellow").strip(),
            "font_family": str(payload.get("font_family") or "default").strip().lower(),
            "font_size": str(payload.get("font_size") or "10.5").strip(),
            "line_height": str(payload.get("line_height") or "1.42").strip(),
            "bold_headings": str(payload.get("bold_headings", "1")).strip().lower() not in ("0", "false", "no", "off"),
            "bold_roles": str(payload.get("bold_roles", "1")).strip().lower() not in ("0", "false", "no", "off"),
            "bold_body": str(payload.get("bold_body", "0")).strip().lower() in ("1", "true", "yes", "on"),
            "uppercase_headings": str(payload.get("uppercase_headings", "1")).strip().lower() not in ("0", "false", "no", "off"),
            "name": str(payload.get("name") or "").strip(),
            "title": str(payload.get("title") or "").strip(),
            "email": str(payload.get("email") or "").strip(),
            "phone": str(payload.get("phone") or "").strip(),
            "location": str(payload.get("location") or "").strip(),
            "linkedin": str(payload.get("linkedin") or "").strip(),
            "portfolio": str(payload.get("portfolio") or "").strip(),
            "summary": str(payload.get("summary") or "").strip(),
            "skills": skills_list,
            "experience": exp_items,
            "education": edu_items,
            "projects": proj_items,
            "certifications": str(payload.get("certifications") or "").strip(),
            "languages": str(payload.get("languages") or "").strip(),
        }

    @staticmethod
    def save_master_profile(payload, user_id=None):
        """Persist master profile per account (or global guest slot when signed out)."""
        init_db()
        profile = CandidateProfileService.normalize_profile(payload)
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as conn:
            if user_id:
                conn.execute(
                    """
                    INSERT INTO user_profiles (user_id, profile_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        profile_json = excluded.profile_json,
                        updated_at = excluded.updated_at
                    """,
                    (int(user_id), json.dumps(profile), now),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO master_profile (id, profile_json, updated_at)
                    VALUES (1, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        profile_json = excluded.profile_json,
                        updated_at = excluded.updated_at
                    """,
                    (json.dumps(profile), now),
                )
            conn.commit()
        return {"profile": profile, "updated_at": now}

    @staticmethod
    def get_master_profile(user_id=None):
        """Retrieve master profile for the signed-in account (or guest slot)."""
        init_db()
        with get_connection(readonly=True) as conn:
            if user_id:
                row = conn.execute("SELECT profile_json, updated_at FROM user_profiles WHERE user_id = ?", (int(user_id),)).fetchone()
            else:
                row = conn.execute("SELECT profile_json, updated_at FROM master_profile WHERE id = 1").fetchone()
        if not row:
            return None
        try:
            profile = json.loads(row["profile_json"])
        except ValueError:
            return None
        return {"profile": profile, "updated_at": row["updated_at"]}

    @staticmethod
    def build_evidence_corpus(profile):
        """
        Return verified evidence text segmented by source so matching/optimization
        can prove which skills are backed by actual projects, internships, or work.
        """
        p = CandidateProfileService.normalize_profile(profile)
        exp_text = "\n".join(
            " ".join([e.get("role", ""), e.get("company", ""), e.get("dates", ""), e.get("highlights", "")])
            for e in p["experience"]
        )
        proj_text = "\n".join(
            " ".join([pr.get("name", ""), pr.get("tech", ""), pr.get("highlights", "")])
            for pr in p["projects"]
        )
        edu_text = "\n".join(
            " ".join([ed.get("degree", ""), ed.get("school", ""), ed.get("dates", ""), ed.get("details", "")])
            for ed in p["education"]
        )
        cert_text = p["certifications"]
        listed_skills = p["skills"]
        full_text = "\n".join([
            p["title"], p["summary"], ", ".join(listed_skills),
            exp_text, proj_text, edu_text, cert_text,
        ])

        verified_exp_skills = set(
            s.lower() for s in SkillExtractionService.extract_flat(exp_text + "\n" + proj_text)
        )
        all_detected = SkillExtractionService.extract_flat(full_text)
        merged_map = {}
        for s in listed_skills + all_detected:
            merged_map.setdefault(s.lower(), s)

        return {
            "profile": p,
            "full_text": full_text,
            "experience_text": exp_text,
            "project_text": proj_text,
            "education_text": edu_text,
            "certifications_list": _split_lines(cert_text),
            "listed_skills": listed_skills,
            "all_skills": list(merged_map.values()),
            "verified_experience_skill_keys": verified_exp_skills,
        }
