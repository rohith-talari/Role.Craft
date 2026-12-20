"""
KeywordAnalysisService — Evaluates JD keyword coverage, term repetition,
weak bullet openers, spelling/typo anomalies, and terminology consistency.
"""

import re
from collections import Counter

WEAK_PHRASE_PATTERNS = [
    r"\bworked on\b",
    r"\bhelped with\b",
    r"\bresponsible for\b",
    r"\bassisted in\b",
    r"\btasked with\b",
    r"\bdid\b\s+(?:the|a|some)\b",
    r"\bmisc\b",
    r"\betc\.\b",
]

COMMON_TYPOS = {
    "recieve": "receive",
    "seperate": "separate",
    "occured": "occurred",
    "definately": "definitely",
    "enviroment": "environment",
    "managment": "management",
    "developement": "development",
    "experiance": "experience",
    "responsibilites": "responsibilities",
    "profesional": "professional",
    "communcation": "communication",
    "javscript": "JavaScript",
    "pyhton": "Python",
    "postgre": "PostgreSQL",
    "kubernates": "Kubernetes",
    "architecure": "architecture",
    "algorithim": "algorithm",
    "databse": "database",
    "implmented": "implemented",
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "have", "will",
    "are", "our", "you", "not", "but", "can", "was", "were", "has", "had",
    "about", "into", "over", "more", "than", "also", "such", "their", "they",
    "them", "all", "any", "each", "work", "using", "used", "years", "year",
}

TERMINOLOGY_PAIRS = [
    ("javascript", "js", "JavaScript vs JS"),
    ("typescript", "ts", "TypeScript vs TS"),
    ("kubernetes", "k8s", "Kubernetes vs K8s"),
    ("machine learning", "ml", "Machine Learning vs ML"),
    ("postgresql", "postgres", "PostgreSQL vs Postgres"),
]


class KeywordAnalysisService:
    """Performs deep keyword and content-quality diagnostics on resume text."""

    @staticmethod
    def analyze(resume_text, jd_keywords=None):
        text = str(resume_text or "")
        low = text.lower()
        jd_kws = [k for k in (jd_keywords or []) if str(k).strip()]

        matched_keywords = []
        missing_keywords = []
        for kw in jd_kws:
            if re.search(rf"(?<![a-z0-9]){re.escape(kw.lower())}(?![a-z0-9])", low):
                matched_keywords.append(kw)
            else:
                missing_keywords.append(kw)

        coverage_pct = round((len(matched_keywords) / len(jd_kws)) * 100) if jd_kws else None

        # Repetition check (non-stopword tokens appearing excessively)
        tokens = [t for t in re.findall(r"\b[a-z]{4,}\b", low) if t not in STOPWORDS]
        counts = Counter(tokens)
        repeated_words = [
            {"word": w, "count": c}
            for w, c in counts.most_common(6)
            if c >= 7
        ]

        # Weak bullet phrasing
        weak_phrases = []
        for pat in WEAK_PHRASE_PATTERNS:
            hits = re.findall(pat, low)
            if hits:
                weak_phrases.append(hits[0].strip())

        # Common typo detection
        typos = []
        word_set = set(re.findall(r"\b[a-z]+\b", low))
        for bad, fix in COMMON_TYPOS.items():
            if bad in word_set:
                typos.append({"found": bad, "suggestion": fix})

        # Terminology inconsistency
        inconsistencies = []
        for full_form, short_form, label in TERMINOLOGY_PAIRS:
            has_full = bool(re.search(rf"\b{re.escape(full_form)}\b", low))
            has_short = bool(re.search(rf"\b{re.escape(short_form)}\b", low))
            if has_full and has_short:
                inconsistencies.append(label)

        return {
            "total_jd_keywords": len(jd_kws),
            "matched_keywords": matched_keywords,
            "missing_keywords": missing_keywords,
            "coverage_pct": coverage_pct,
            "repeated_words": repeated_words,
            "weak_phrases": sorted(set(weak_phrases)),
            "typos": typos,
            "terminology_inconsistencies": inconsistencies,
        }
