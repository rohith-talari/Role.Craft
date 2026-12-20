"""
ATSValidationService — Independent technical ATS Friendliness Analyzer (total = 100%):
A. Document Structure     (25 pts)
B. Formatting             (25 pts)
C. Parsing Compatibility  (25 pts)
D. Content Quality        (25 pts)

Strictly measures technical document parsability & readability — completely separate
from JD content match score. Never claims guaranteed acceptance by any real ATS vendor.
"""


class ATSValidationService:
    """Evaluates document structure, formatting, parsing reliability, and content hygiene."""

    @staticmethod
    def evaluate(parsed_resume, keyword_report=None):
        meta = parsed_resume.get("meta") or {}
        headings = set(parsed_resume.get("detected_headings") or [])
        contact = parsed_resume.get("contact") or {}
        dates = parsed_resume.get("dates") or {}
        bullets = parsed_resume.get("bullets") or {}
        sections = parsed_resume.get("sections") or {}
        kw = keyword_report or {}

        issues = []
        critical_errors = []

        def check(bucket_list, pts_awarded, pts_max, ok, title, detail, severity="warning"):
            bucket_list.append({
                "ok": ok,
                "label": title,
                "detail": detail,
                "points": round(pts_awarded, 1),
                "max": round(pts_max, 1),
                "severity": "pass" if ok else severity,
            })
            if not ok:
                item = {"severity": severity, "category": title, "message": detail}
                issues.append(item)
                if severity == "critical":
                    critical_errors.append(item)
            return pts_awarded

        # ---- A. Document Structure (25 pts) ----
        a_checks = []
        a_score = 0.0
        core_headings = {"summary", "experience", "projects", "education", "skills"}
        found_core = len(core_headings.intersection(headings))
        a_score += check(
            a_checks,
            (found_core / 5) * 7, 7,
            found_core >= 4,
            "Standard section headings",
            f"Detected {found_core}/5 standard headings ({', '.join(sorted(core_headings.intersection(headings))) or 'none'}).",
            severity="warning" if found_core >= 2 else "critical",
        )
        has_contact = bool(contact.get("email") and contact.get("phone"))
        a_score += check(
            a_checks,
            6 if has_contact else (3 if contact.get("email") or contact.get("phone") else 0), 6,
            has_contact,
            "Contact info visibility",
            "Email and phone clearly visible." if has_contact else "Email or phone number not clearly detected in main body.",
            severity="critical",
        )
        a_score += check(a_checks, 3 if "education" in headings else 0, 3, "education" in headings, "Education section", "Education section detected." if "education" in headings else "Missing standard 'Education' heading.")
        a_score += check(a_checks, 3 if "experience" in headings else 0, 3, "experience" in headings, "Experience section", "Experience section detected." if "experience" in headings else "Missing standard 'Experience' heading.")
        a_score += check(a_checks, 3 if "projects" in headings else 0, 3, "projects" in headings, "Projects section", "Projects section detected." if "projects" in headings else "Missing standard 'Projects' heading.")
        a_score += check(a_checks, 3 if "skills" in headings else 0, 3, "skills" in headings, "Skills section", "Skills section detected." if "skills" in headings else "Missing standard 'Skills' heading.")

        # ---- B. Formatting (25 pts) ----
        b_checks = []
        b_score = 0.0
        single_col = not meta.get("two_column_detected", False)
        b_score += check(
            b_checks, 5 if single_col else 1.5, 5, single_col,
            "Single-column readability",
            "Linear single-column flow." if single_col else "Two-column layout detected — legacy ATS parsers may scramble reading order.",
            severity="warning",
        )
        no_tables = not meta.get("has_tables", False)
        b_score += check(
            b_checks, 4 if no_tables else 1, 4, no_tables,
            "Avoidance of complex tables",
            "No layout tables detected." if no_tables else f"Detected {meta.get('table_count', 1)} table(s) — avoid tables for core text layout.",
            severity="warning",
        )
        no_textboxes = not meta.get("has_text_boxes", False)
        b_score += check(
            b_checks, 4 if no_textboxes else 1, 4, no_textboxes,
            "Avoidance of text boxes",
            "No floating text boxes detected." if no_textboxes else "Text boxes detected — many ATS tools skip text inside Word text boxes.",
            severity="critical",
        )
        no_graphics = not meta.get("has_images", False)
        b_score += check(
            b_checks, 3 if no_graphics else 1, 3, no_graphics,
            "Avoidance of unnecessary graphics",
            "No embedded graphics/images detected." if no_graphics else f"Detected {meta.get('image_count', 1)} image/graphic element(s) — ensure key text is never inside images.",
            severity="warning",
        )
        font_cnt = meta.get("font_count", 0)
        consistent_fonts = font_cnt <= 3
        b_score += check(
            b_checks, 3 if consistent_fonts else 1.5, 3, consistent_fonts,
            "Consistent typography",
            f"{font_cnt or 1} font family/families detected." if consistent_fonts else f"{font_cnt} different fonts detected — stick to 1–2 clean fonts.",
        )
        consistent_dates = dates.get("consistent_formatting", True)
        b_score += check(
            b_checks, 3 if consistent_dates else 1.5, 3, consistent_dates,
            "Consistent date formatting",
            "Date formatting appears consistent." if consistent_dates else "Mixed date formats detected (e.g., 'Jan 2023' vs '2023'). Standardize across entries.",
        )
        has_bullets = bullets.get("has_bullets", False)
        b_score += check(
            b_checks, 3 if has_bullets else 1, 3, has_bullets,
            "Proper bullet formatting",
            f"Detected {bullets.get('bullet_count', 0)} bulleted lines." if has_bullets else "Few or no standard bullet points detected — use clean bullets for scannability.",
        )

        # ---- C. Parsing Compatibility (25 pts) ----
        c_checks = []
        c_score = 0.0
        ocr_needed = meta.get("ocr_needed", False)
        c_score += check(
            c_checks, 0 if ocr_needed else 6, 6, not ocr_needed,
            "Extractable text (OCR check)",
            "Text is cleanly extractable and selectable." if not ocr_needed else "Image-based/scanned PDF detected — OCR is required before ATS or automated auditing can read content accurately.",
            severity="critical",
        )
        order_ok = not meta.get("reading_order_issue", False)
        c_score += check(
            c_checks, 4 if order_ok else 1.5, 4, order_ok,
            "Correct reading order",
            "Reading order flows cleanly top-to-bottom." if order_ok else "Multi-column layout may interleave lines during ATS text extraction.",
        )
        not_corrupt = not meta.get("corrupted", False)
        c_score += check(
            c_checks, 3 if not_corrupt else 0, 3, not_corrupt,
            "No corrupted glyphs",
            "No corrupted or replacement characters found." if not_corrupt else "Garbled/unrecognized Unicode replacement glyphs detected in PDF text stream.",
            severity="critical",
        )
        hf_ok = not contact.get("contact_in_header_footer_risk", False)
        c_score += check(
            c_checks, 3 if hf_ok else 1, 3, hf_ok,
            "Header/footer parsing safety",
            "Contact details are in the main document body." if hf_ok else "Contact details may sit in header/footer margin zones that older ATS tools skip.",
        )
        c_score += check(
            c_checks, 3 if has_contact else 1, 3, has_contact,
            "Contact information extraction",
            f"Extracted email ({contact.get('email') or 'missing'}) & phone ({contact.get('phone') or 'missing'}).",
            severity="critical" if not has_contact else "warning",
        )
        sec_ok = len(headings) >= 3
        c_score += check(
            c_checks, 3 if sec_ok else 1, 3, sec_ok,
            "Section detection",
            f"Parser identified {len(headings)} recognizable sections.",
        )
        dates_ok = dates.get("extracted_count", 0) >= 1
        c_score += check(
            c_checks, 3 if dates_ok else 0, 3, dates_ok,
            "Date extraction",
            f"Extracted {dates.get('extracted_count', 0)} date marker(s)." if dates_ok else "No timeline dates detected — add clear year ranges (e.g. 2022 - 2024).",
        )

        # ---- D. Content Quality (25 pts) ----
        d_checks = []
        d_score = 0.0
        cov = kw.get("coverage_pct")
        if cov is None:
            kw_ok = len(parsed_resume.get("skills") or []) >= 5
            d_score += check(d_checks, 6 if kw_ok else 3, 6, kw_ok, "Keyword relevance", f"{len(parsed_resume.get('skills') or [])} recognizable technical/soft skills detected.")
        else:
            d_score += check(d_checks, round((cov / 100.0) * 6, 1), 6, cov >= 50, "Keyword relevance", f"{cov}% of JD keywords detected in document text.")

        rep_ok = len(kw.get("repeated_words") or []) <= 1
        d_score += check(
            d_checks, 4 if rep_ok else 2, 4, rep_ok,
            "Low unnecessary repetition",
            "Word variety looks balanced." if rep_ok else f"Heavy repetition detected: {', '.join(r['word'] for r in kw.get('repeated_words', [])[:3])}.",
        )
        weak = kw.get("weak_phrases") or []
        d_score += check(
            d_checks, 4 if not weak else 1.5, 4, not weak,
            "Strong bullet phrasing",
            "No passive/weak bullet openers detected." if not weak else f"Weak phrases found ({', '.join(weak[:3])}) — replace with strong action verbs.",
        )
        proj_len = len(sections.get("projects", ""))
        proj_ok = proj_len >= 60 or not sections.get("projects")
        d_score += check(
            d_checks, 4 if proj_len >= 60 else (2 if proj_len > 0 else 1), 4, proj_len >= 60,
            "Project description clarity",
            "Project descriptions include clear detail." if proj_len >= 60 else "Expand project descriptions with tech stack, scope, and verifiable outcomes.",
        )
        incons = kw.get("terminology_inconsistencies") or []
        d_score += check(
            d_checks, 3 if not incons else 1.5, 3, not incons,
            "Consistent terminology",
            "Consistent technical naming." if not incons else f"Mixed naming detected: {', '.join(incons)}.",
        )
        typos = kw.get("typos") or []
        d_score += check(
            d_checks, 4 if not typos else 1, 4, not typos,
            "Spelling & grammar check",
            "No common spelling issues flagged." if not typos else f"Potential typo(s): {', '.join(t['found'] + ' -> ' + t['suggestion'] for t in typos[:3])}.",
        )

        total = round(min(100.0, a_score + b_score + c_score + d_score))
        label = "ATS-Friendly" if total >= 80 else ("Needs Tuning" if total >= 55 else "High Parsing Risk")

        categories = [
            {"key": "document_structure", "label": "Document Structure", "score": round(a_score, 1), "max": 25, "checks": a_checks},
            {"key": "formatting", "label": "Formatting", "score": round(b_score, 1), "max": 25, "checks": b_checks},
            {"key": "parsing_compatibility", "label": "Parsing Compatibility", "score": round(c_score, 1), "max": 25, "checks": c_checks},
            {"key": "content_quality", "label": "Content Quality", "score": round(d_score, 1), "max": 25, "checks": d_checks},
        ]

        return {
            "score": total,
            "label": label,
            "ocr_needed": ocr_needed,
            "extraction_confidence": round(meta.get("extraction_confidence", 0.9), 2),
            "categories": categories,
            "issues": issues,
            "critical_errors": critical_errors,
            "disclaimer": "Technical compatibility estimate based on parsing heuristics — does not guarantee acceptance by any commercial ATS platform.",
        }
