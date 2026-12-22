"""
ResumeTruthService — Module 2: Resume Truth Engine.
Verifies resume statements against the candidate's saved master profile / evidence corpus
and classifies each claim as: supported | partially_supported | unverified | contradictory.
Never fabricates facts or approves unverified claims automatically.
"""

import json
import re
from services.ai_provider_service import AIProviderService
from services.candidate_profile_service import CandidateProfileService
from services.prompts import SAFETY_PREAMBLE
from services.skill_extraction_service import SkillExtractionService
from services.skill_matching_service import RELATED_SKILLS

TRUTH_SYSTEM = (
    f"{SAFETY_PREAMBLE}\n"
    "You are RoleCraft Resume Truth Engine. Review candidate resume claims against their verified master profile. "
    "Add concise, constructive verification notes (never mark contradictory dates or invented numbers as supported). "
    "Return JSON: {\"notes\": [{\"index\": int, \"reason\": string}]}."
)

NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?%?\b")
YEAR_RANGE_RE = re.compile(r"\b(19\d{2}|20\d{2})\s*[-–—]\s*(19\d{2}|20\d{2}|present|current)\b", re.IGNORECASE)


def _extract_claims(resume_text):
    claims = []
    for raw in str(resume_text or "").splitlines():
        line = re.sub(r"^\s*[-•*]\s*", "", raw).strip()
        if len(line) >= 18:
            claims.append(line)
    return claims[:30]


class ResumeTruthService:
    """Factual verification engine comparing draft resume claims against verified profile."""

    @staticmethod
    def verify(resume_text, profile):
        corpus = CandidateProfileService.build_evidence_corpus(profile)
        verified_text_low = corpus["full_text"].lower()
        verified_skills = {s.lower() for s in corpus["all_skills"]}
        verified_numbers = set(NUMBER_RE.findall(corpus["full_text"]))
        verified_years = set(re.findall(r"\b(?:19\d{2}|20\d{2})\b", corpus["full_text"]))

        claims = _extract_claims(resume_text)
        results = []
        counts = {"supported": 0, "partially_supported": 0, "unverified": 0, "contradictory": 0}

        for claim in claims:
            claim_skills = [s.lower() for s in SkillExtractionService.extract_flat(claim)]
            claim_nums = set(NUMBER_RE.findall(claim))
            claim_years = set(re.findall(r"\b(?:19\d{2}|20\d{2})\b", claim))

            reasons = []
            status = "supported"

            # Check year / date contradiction
            missing_years = [y for y in claim_years if verified_years and y not in verified_years]
            missing_nums = [n for n in claim_nums if n not in verified_numbers and n not in claim_years]
            missing_skills = [s for s in claim_skills if s not in verified_skills]

            if missing_years:
                status = "contradictory"
                reasons.append(f"Date year(s) {', '.join(missing_years)} conflict with or do not appear in your saved profile.")
            elif claim.lower() in verified_text_low and not missing_nums and not missing_skills:
                status = "supported"
                reasons.append("Exact statement matches your verified profile evidence.")
            elif missing_nums:
                status = "unverified"
                reasons.append(f"Metric/number(s) {', '.join(sorted(missing_nums))} are not present in your saved profile — confirm before keeping.")
            elif missing_skills:
                # Check if related skill exists
                related_ok = False
                for ms in missing_skills:
                    if any(cand_k in verified_skills for cand_k, _ in RELATED_SKILLS.get(ms, [])):
                        related_ok = True
                status = "partially_supported" if related_ok else "unverified"
                reasons.append(f"Skill(s) {', '.join(missing_skills)} not explicitly backed by your saved profile.")
            else:
                # Token overlap fallback
                c_words = set(re.findall(r"\b[a-z]{4,}\b", claim.lower()))
                v_words = set(re.findall(r"\b[a-z]{4,}\b", verified_text_low))
                overlap = (len(c_words.intersection(v_words)) / len(c_words)) if c_words else 1.0
                if overlap >= 0.7:
                    status = "supported"
                    reasons.append("Core terms and technologies match your verified profile.")
                elif overlap >= 0.4:
                    status = "partially_supported"
                    reasons.append("Partially matches your saved profile; double-check exact wording.")
                else:
                    status = "unverified"
                    reasons.append("Statement could not be verified against your saved profile.")

            counts[status] += 1
            results.append({
                "claim": claim,
                "status": status,
                "requires_confirmation": status != "supported",
                "reasons": reasons,
            })

        # Optional live Gemini verification explanations (keeps hard deterministic statuses safe!)
        mode = "deterministic"
        if results and AIProviderService.status()["configured"]:
            compact_claims = [{"index": i, "claim": r["claim"], "status": r["status"]} for i, r in enumerate(results[:15])]
            ai_data, meta = AIProviderService.complete_json(
                TRUTH_SYSTEM,
                f"VERIFIED_PROFILE_SUMMARY:\n{corpus['full_text'][:3000]}\n\nCLAIMS:\n{json.dumps(compact_claims)}",
                validator=lambda d: isinstance(d.get("notes"), list),
                endpoint="/api/truth-check",
                timeout=20,
            )
            if ai_data and meta.get("used_ai"):
                for n in ai_data.get("notes") or []:
                    if not isinstance(n, dict):
                        continue
                    idx = n.get("index")
                    reason = str(n.get("reason") or "").strip()
                    if isinstance(idx, int) and 0 <= idx < len(results) and reason:
                        results[idx]["reasons"].append(f"AI note: {reason[:220]}")
                mode = f"ai:{meta['provider']}"

        total = len(results) or 1
        trust_score = round(((counts["supported"] + 0.5 * counts["partially_supported"]) / total) * 100) if results else 100
        return {
            "trust_score": trust_score,
            "counts": counts,
            "total_claims": len(results),
            "results": results,
            "mode": mode,
            "disclaimer": "Always confirm any partially supported, unverified, or contradictory statement before exporting your resume.",
        }
