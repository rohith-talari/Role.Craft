"""
ResumeParserService — Extracts text, sections, contact info, dates, bullets,
and real document-layout metadata from uploaded PDF / DOCX files (or saved
Rolecraft resume versions) for independent ATS & JD auditing.
"""

import io
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter

from services.skill_extraction_service import SkillExtractionService

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

SECTION_HEADERS = {
    "summary": re.compile(r"^(?:professional\s+summary|summary|profile|objective|about\s+me|career\s+summary)\s*:?$", re.IGNORECASE),
    "experience": re.compile(r"^(?:work\s+experience|professional\s+experience|experience|employment|internships?|career\s+history)\s*:?$", re.IGNORECASE),
    "projects": re.compile(r"^(?:projects?|selected\s+projects?|key\s+projects?|personal\s+projects?|academic\s+projects?)\s*:?$", re.IGNORECASE),
    "education": re.compile(r"^(?:education|academic\s+background|academics|qualifications)\s*:?$", re.IGNORECASE),
    "skills": re.compile(r"^(?:skills?|core\s+skills?|technical\s+skills?|technologies|tech\s+stack|competencies)\s*:?$", re.IGNORECASE),
    "certifications": re.compile(r"^(?:certifications?|certificates?|licenses?|credentials)\s*:?$", re.IGNORECASE),
    "languages": re.compile(r"^(?:languages?)\s*:?$", re.IGNORECASE),
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s\-.]?)?(?:\(?\d{2,4}\)?[\s\-.]?)\d{3,5}[\s\-.]?\d{3,5}")
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in/[A-Za-z0-9\-_%]+|github\.com/[A-Za-z0-9\-_%]+)", re.IGNORECASE)
DATE_RANGE_RE = re.compile(r"\b(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+)?(?:19\d{2}|20\d{2})\s*(?:[-–—]|to)\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+)?(?:19\d{2}|20\d{2}|present|current|now)\b", re.IGNORECASE)
SINGLE_YEAR_RE = re.compile(r"\b(?:19\d{2}|20\d{2})\b")
BULLET_RE = re.compile(r"^\s*(?:[-•*●▪◦‣–]|\d+[.)])\s+")


class ResumeParseError(ValueError):
    """Raised when an uploaded resume is invalid, unsupported, or unreadable."""


def _detect_sections(text):
    sections = {k: [] for k in SECTION_HEADERS}
    sections["header"] = []
    detected_headings = []
    current = "header"

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        matched = None
        if len(line) <= 45:
            for key, pat in SECTION_HEADERS.items():
                if pat.match(line):
                    matched = key
                    detected_headings.append(key)
                    break
        if matched:
            current = matched
            continue
        sections[current].append(line)

    return {k: "\n".join(v).strip() for k, v in sections.items()}, sorted(set(detected_headings))


def _extract_contact(text, header_footer_text=""):
    combined_email = EMAIL_RE.findall(text or "")
    combined_phone = [m.strip() for m in PHONE_RE.findall(text or "") if sum(ch.isdigit() for ch in m) >= 8]
    urls = URL_RE.findall(text or "")
    linkedin = next((u for u in urls if "linkedin" in u.lower()), "")
    portfolio = next((u for u in urls if "github" in u.lower()), "")

    header_risk = False
    if header_footer_text:
        if (EMAIL_RE.search(header_footer_text) or PHONE_RE.search(header_footer_text)):
            # Contact only appears inside page header/footer zone
            body_email = EMAIL_RE.search(text or "")
            if not body_email or (EMAIL_RE.search(header_footer_text) and header_footer_text.strip() and text.count(EMAIL_RE.search(header_footer_text).group(0)) == 1):
                header_risk = True

    first_line = next((ln.strip() for ln in (text or "").splitlines() if 2 <= len(ln.strip()) <= 50 and "@" not in ln), "")
    return {
        "name": first_line,
        "email": combined_email[0] if combined_email else "",
        "phone": combined_phone[0] if combined_phone else "",
        "linkedin": linkedin,
        "portfolio": portfolio,
        "contact_in_header_footer_risk": header_risk,
    }


def _extract_dates(text):
    ranges = DATE_RANGE_RE.findall(text or "")
    years = SINGLE_YEAR_RE.findall(text or "")
    month_year_hits = len(re.findall(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(?:19\d{2}|20\d{2})\b", text or "", re.IGNORECASE))
    year_only_hits = max(0, len(ranges) * 2 - month_year_hits)
    consistent = True
    if month_year_hits > 0 and year_only_hits >= 2:
        consistent = False
    elif not ranges and len(years) >= 2:
        consistent = True
    return {
        "date_ranges": ranges[:12],
        "years": sorted(set(years)),
        "consistent_formatting": consistent,
        "extracted_count": len(ranges) or len(years),
    }


def _build_bullet_stats(text):
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    bullet_lines = [ln for ln in lines if BULLET_RE.match(ln)]
    return {
        "total_lines": len(lines),
        "bullet_count": len(bullet_lines),
        "has_bullets": len(bullet_lines) >= 2,
    }


def _parse_pdf_bytes(file_bytes, filename):
    if not file_bytes.startswith(b"%PDF-"):
        raise ResumeParseError("Invalid PDF file signature. Please upload a valid, uncorrupted PDF.")

    meta = {
        "file_type": "pdf",
        "filename": filename,
        "page_count": 0,
        "two_column_detected": False,
        "has_tables": False,
        "has_text_boxes": False,
        "has_images": False,
        "image_count": 0,
        "font_count": 0,
        "fonts": [],
        "header_footer_text": "",
        "ocr_needed": False,
        "corrupted": False,
        "reading_order_issue": False,
        "extraction_confidence": 0.95,
    }

    text_chunks = []
    header_footer_chunks = []

    try:
        import pymupdf
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
        meta["page_count"] = len(doc)
        if meta["page_count"] == 0:
            raise ResumeParseError("PDF contains zero pages.")

        font_counter = Counter()
        total_images = 0
        two_col_pages = 0

        for page in doc:
            total_images += len(page.get_images(full=False))
            pw = page.rect.width or 595.0
            ph = page.rect.height or 842.0

            blocks = page.get_text("blocks") or []
            # Text blocks are (x0, y0, x1, y1, text, block_no, block_type)
            text_blocks = [b for b in blocks if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()]

            # Detect two-column layout: distinct left & right narrow blocks overlapping vertically
            left_blocks = [b for b in text_blocks if b[2] < pw * 0.56 and (b[2] - b[0]) < pw * 0.52]
            right_blocks = [b for b in text_blocks if b[0] > pw * 0.34 and (b[2] - b[0]) < pw * 0.62]
            overlap_pairs = 0
            for lb in left_blocks:
                for rb in right_blocks:
                    if min(lb[3], rb[3]) - max(lb[1], rb[1]) > 8 and rb[0] > lb[2] - 20:
                        overlap_pairs += 1
            if overlap_pairs >= 2:
                two_col_pages += 1

            # Header / footer margin zones
            for b in text_blocks:
                if b[3] < ph * 0.065 or b[1] > ph * 0.935:
                    header_footer_chunks.append(str(b[4]).strip())

            # Collect fonts
            try:
                pdict = page.get_text("dict")
                for b in pdict.get("blocks", []):
                    for ln in b.get("lines", []):
                        for sp in ln.get("spans", []):
                            fname = (sp.get("font") or "").split("+")[-1].strip()
                            if fname:
                                font_counter[fname] += 1
            except Exception:
                pass

            page_txt = page.get_text("text") or ""
            text_chunks.append(page_txt)

        doc.close()
        meta["image_count"] = total_images
        meta["has_images"] = total_images > 0
        meta["two_column_detected"] = two_col_pages > 0
        meta["reading_order_issue"] = meta["two_column_detected"]
        meta["fonts"] = [f for f, _ in font_counter.most_common(8)]
        meta["font_count"] = len(font_counter)
        meta["header_footer_text"] = "\n".join(header_footer_chunks)
    except ResumeParseError:
        raise
    except Exception:
        # Fallback to PyPDF2 before declaring corruption
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            meta["page_count"] = len(reader.pages)
            for page in reader.pages:
                text_chunks.append(page.extract_text() or "")
            meta["extraction_confidence"] = 0.78
        except Exception as exc:
            raise ResumeParseError(f"Could not read PDF (file may be corrupted or encrypted): {type(exc).__name__}")

    full_text = "\n".join(text_chunks).strip()
    alpha_count = sum(1 for ch in full_text if ch.isalnum())

    if alpha_count < 40:
        meta["ocr_needed"] = True
        meta["extraction_confidence"] = 0.12 if meta["has_images"] else 0.05
    elif meta["two_column_detected"]:
        meta["extraction_confidence"] = min(meta["extraction_confidence"], 0.76)

    # Check garbled/replacement characters
    replacement_ratio = full_text.count("\ufffd") / max(1, len(full_text))
    if replacement_ratio > 0.02:
        meta["corrupted"] = True
        meta["extraction_confidence"] = min(meta["extraction_confidence"], 0.45)

    return full_text, meta


def _parse_docx_bytes(file_bytes, filename):
    if not file_bytes.startswith(b"PK\x03\x04"):
        raise ResumeParseError("Invalid DOCX file. Please upload a valid .docx document.")

    meta = {
        "file_type": "docx",
        "filename": filename,
        "page_count": 1,
        "two_column_detected": False,
        "has_tables": False,
        "table_count": 0,
        "has_text_boxes": False,
        "has_images": False,
        "image_count": 0,
        "font_count": 0,
        "fonts": [],
        "header_footer_text": "",
        "ocr_needed": False,
        "corrupted": False,
        "reading_order_issue": False,
        "extraction_confidence": 0.96,
    }

    try:
        zf = zipfile.ZipFile(io.BytesIO(file_bytes), "r")
    except zipfile.BadZipFile:
        raise ResumeParseError("Corrupted DOCX archive. Please re-save the file and upload again.")

    with zf:
        names = zf.namelist()
        if "word/document.xml" not in names:
            raise ResumeParseError("Invalid DOCX structure (missing word/document.xml).")

        # Detect embedded media/images
        media_files = [n for n in names if n.startswith("word/media/")]
        meta["image_count"] = len(media_files)
        meta["has_images"] = len(media_files) > 0

        try:
            doc_xml = zf.read("word/document.xml")
            root = ET.fromstring(doc_xml)
        except Exception:
            raise ResumeParseError("Corrupted DOCX XML content.")

        w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        # Detect tables, textboxes, columns, drawings, fonts
        tables = root.findall(f".//{w_ns}tbl")
        meta["table_count"] = len(tables)
        meta["has_tables"] = len(tables) > 0

        # Text boxes in Word OOXML
        xml_str = doc_xml.decode("utf-8", errors="ignore")
        if "txbxContent" in xml_str or "v:textbox" in xml_str:
            meta["has_text_boxes"] = True
        if "<w:cols" in xml_str and re.search(r'<w:cols[^>]*w:num="[2-9]"', xml_str):
            meta["two_column_detected"] = True
            meta["reading_order_issue"] = True
        if "<w:drawing" in xml_str or "<w:pict" in xml_str:
            meta["has_images"] = True

        fonts = Counter()
        for rf in root.findall(f".//{w_ns}rFonts"):
            ascii_f = rf.attrib.get(f"{w_ns}ascii")
            if ascii_f:
                fonts[ascii_f] += 1
        meta["fonts"] = [f for f, _ in fonts.most_common(8)]
        meta["font_count"] = len(fonts)

        # Extract paragraphs cleanly (preserve bullets if list numbering XML present)
        paragraphs = []
        for p in root.findall(f".//{w_ns}p"):
            texts = [t.text or "" for t in p.findall(f".//{w_ns}t")]
            line = "".join(texts).strip()
            if not line:
                continue
            has_num = p.find(f".//{w_ns}numPr") is not None
            if has_num and not BULLET_RE.match(line):
                line = f"• {line}"
            paragraphs.append(line)

        # Header & footer XML extraction
        hf_chunks = []
        for name in names:
            if re.match(r"word/(?:header|footer)\d*\.xml$", name):
                try:
                    hf_root = ET.fromstring(zf.read(name))
                    hf_txt = " ".join((t.text or "") for t in hf_root.findall(f".//{w_ns}t")).strip()
                    if hf_txt:
                        hf_chunks.append(hf_txt)
                except Exception:
                    pass
        meta["header_footer_text"] = "\n".join(hf_chunks)

    full_text = "\n".join(paragraphs).strip()
    if sum(1 for ch in full_text if ch.isalnum()) < 25:
        meta["ocr_needed"] = meta["has_images"]
        meta["extraction_confidence"] = 0.25 if meta["has_images"] else 0.1
    elif meta["has_tables"] or meta["has_text_boxes"]:
        meta["extraction_confidence"] = 0.84

    return full_text, meta


class ResumeParserService:
    """Parses uploaded PDF/DOCX resumes or saved structured Rolecraft versions."""

    @staticmethod
    def parse_upload(file_bytes, filename):
        if not file_bytes:
            raise ResumeParseError("Uploaded file is empty.")
        if len(file_bytes) > MAX_UPLOAD_BYTES:
            raise ResumeParseError("File exceeds maximum allowed size of 10 MB.")

        lower_name = (filename or "").lower()
        if lower_name.endswith(".pdf"):
            full_text, meta = _parse_pdf_bytes(file_bytes, filename)
        elif lower_name.endswith(".docx"):
            full_text, meta = _parse_docx_bytes(file_bytes, filename)
        else:
            raise ResumeParseError("Unsupported file type. Upload a PDF (.pdf) or Word (.docx) file.")

        return ResumeParserService._finalize(full_text, meta)

    @staticmethod
    def parse_structured(profile_dict, label="Saved Resume"):
        p = profile_dict or {}
        lines = []
        if p.get("name"):
            lines.append(p["name"])
        if p.get("title"):
            lines.append(p["title"])
        contact_line = " | ".join(x for x in [p.get("email"), p.get("phone"), p.get("location"), p.get("linkedin"), p.get("portfolio")] if x)
        if contact_line:
            lines.append(contact_line)

        if p.get("summary"):
            lines.extend(["SUMMARY", p["summary"]])
        if p.get("experience"):
            lines.append("EXPERIENCE")
            for e in p["experience"]:
                if isinstance(e, dict):
                    lines.append(f"{e.get('role','')} {e.get('dates','')}".strip())
                    lines.append(f"{e.get('company','')} {e.get('location','')}".strip())
                    for bl in str(e.get("highlights", "")).splitlines():
                        if bl.strip():
                            lines.append(f"• {bl.strip().lstrip('-•* ')}")
        if p.get("projects"):
            lines.append("PROJECTS")
            for pr in p["projects"]:
                if isinstance(pr, dict):
                    lines.append(f"{pr.get('name','')} ({pr.get('tech','')}) {pr.get('link','')}".strip())
                    for bl in str(pr.get("highlights", "")).splitlines():
                        if bl.strip():
                            lines.append(f"• {bl.strip().lstrip('-•* ')}")
        if p.get("education"):
            lines.append("EDUCATION")
            for ed in p["education"]:
                if isinstance(ed, dict):
                    lines.append(f"{ed.get('degree','')} {ed.get('dates','')}".strip())
                    lines.append(f"{ed.get('school','')} {ed.get('details','')}".strip())
        skills = p.get("skills") or []
        if skills:
            lines.append("SKILLS")
            lines.append(", ".join(skills) if isinstance(skills, list) else str(skills))
        if p.get("certifications"):
            lines.extend(["CERTIFICATIONS", str(p["certifications"])])
        if p.get("languages"):
            lines.extend(["LANGUAGES", str(p["languages"])])

        template_key = p.get("template", "executive")
        meta = {
            "file_type": "saved",
            "filename": label,
            "page_count": 1,
            "two_column_detected": template_key == "modern",
            "has_tables": False,
            "has_text_boxes": False,
            "has_images": False,
            "image_count": 0,
            "font_count": 2,
            "fonts": ["Segoe UI", "Courier New"],
            "header_footer_text": "",
            "ocr_needed": False,
            "corrupted": False,
            "reading_order_issue": template_key == "modern",
            "extraction_confidence": 1.0,
        }
        parsed = ResumeParserService._finalize("\n".join(lines), meta)
        parsed["structured_profile"] = p
        return parsed

    @staticmethod
    def _finalize(full_text, meta):
        sections, headings = _detect_sections(full_text)
        contact = _extract_contact(full_text, meta.get("header_footer_text", ""))
        dates = _extract_dates(full_text)
        bullets = _build_bullet_stats(full_text)
        skills_struct = SkillExtractionService.extract_structured(full_text)
        skills_flat = SkillExtractionService.extract_flat(full_text)

        return {
            "raw_text": full_text,
            "word_count": len((full_text or "").split()),
            "char_count": len(full_text or ""),
            "meta": meta,
            "sections": sections,
            "detected_headings": headings,
            "contact": contact,
            "dates": dates,
            "bullets": bullets,
            "skills_structured": skills_struct,
            "skills": skills_flat,
        }
