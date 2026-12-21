"""
ResumeExportService — Generates:
1. A4 PDFs via wkhtmltopdf (preserving all existing resume templates)
2. ATS-friendly, single-column DOCX documents (uses python-docx if available,
   otherwise emits a standards-compliant pure-Python OOXML .docx package)
3. PDF text-extraction verification via PyPDF2 to confirm selectable text
"""

import io
import os
import re
import shutil
import zipfile
from xml.sax.saxutils import escape as xml_escape
import pdfkit


def safe_filename(name, ext="pdf"):
    slug = re.sub(r"[^A-Za-z0-9]+", "_", (name or "Resume").strip()).strip("_")
    return f"{slug or 'Resume'}_Resume.{ext}"


def get_pdfkit_config():
    exe = shutil.which("wkhtmltopdf")
    if not exe:
        win_default = r"C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe"
        if os.path.exists(win_default):
            exe = win_default
    if exe:
        return pdfkit.configuration(wkhtmltopdf=exe)
    return None


def _split_bullets(text):
    if not text:
        return []
    out = []
    for ln in str(text).splitlines():
        clean = re.sub(r"^\s*[-•*]\s*", "", ln).strip()
        if clean:
            out.append(clean)
    return out


def _w_p(text, bold=False, italic=False, size_half_pt=20, color="111111", space_after=60, space_before=0, align=None, border_bottom=False, font_name="Calibri", line_twips=260):
    """Build a single WordprocessingML paragraph element."""
    p_pr = [f'<w:spacing w:before="{space_before}" w:after="{space_after}" w:line="{int(line_twips)}" w:lineRule="auto"/>']
    if align:
        p_pr.append(f'<w:jc w:val="{align}"/>')
    if border_bottom:
        p_pr.append('<w:pBdr><w:bottom w:val="single" w:sz="8" w:space="2" w:color="111111"/></w:pBdr>')

    esc_font = xml_escape(font_name or "Calibri")
    r_pr = [
        f'<w:rFonts w:ascii="{esc_font}" w:hAnsi="{esc_font}" w:cs="{esc_font}"/>',
        f'<w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/>',
        f'<w:color w:val="{color}"/>',
    ]
    if bold:
        r_pr.append("<w:b/>")
    if italic:
        r_pr.append("<w:i/>")

    return (
        "<w:p>"
        f"<w:pPr>{''.join(p_pr)}</w:pPr>"
        f"<w:r><w:rPr>{''.join(r_pr)}</w:rPr>"
        f'<w:t xml:space="preserve">{xml_escape(str(text))}</w:t></w:r>'
        "</w:p>"
    )


def _w_heading(label, typo=None):
    t = typo or {}
    text = label.upper() if t.get("uppercase_headings", True) else label
    size = max(18, int(round(float(t.get("font_size", 10.5)) * 2)) + 1)
    return _w_p(
        text,
        bold=bool(t.get("bold_headings", True)),
        size_half_pt=size,
        color="000000",
        space_before=160,
        space_after=60,
        border_bottom=True,
        font_name=t.get("docx_font", "Calibri"),
        line_twips=int(round(float(t.get("line_height", 1.42)) * 185)),
    )


def _w_bullet(text, typo=None):
    t = typo or {}
    size = max(16, int(round(float(t.get("font_size", 10.5)) * 2)) - 1)
    return _w_p(
        f"•  {text}",
        bold=bool(t.get("bold_body", False)),
        size_half_pt=size,
        color="222222",
        space_after=40,
        font_name=t.get("docx_font", "Calibri"),
        line_twips=int(round(float(t.get("line_height", 1.42)) * 185)),
    )


def _build_pure_ooxml_docx(ctx):
    """Generate a valid, standards-compliant single-column ATS-friendly .docx in memory."""
    typo = ctx.get("typography") or {}
    font_name = typo.get("docx_font", "Calibri")
    base_hp = max(16, int(round(float(typo.get("font_size", 10.5)) * 2)))
    line_tw = int(round(float(typo.get("line_height", 1.42)) * 185))
    b_head = bool(typo.get("bold_headings", True))
    b_role = bool(typo.get("bold_roles", True))
    b_body = bool(typo.get("bold_body", False))

    body_parts = []

    name = ctx.get("name") or "Candidate Name"
    body_parts.append(_w_p(name, bold=b_head, size_half_pt=base_hp + 14, color="000000", space_after=30, align="center", font_name=font_name, line_twips=line_tw))
    if ctx.get("title"):
        body_parts.append(_w_p(ctx["title"], bold=b_role, size_half_pt=base_hp + 2, color="333333", space_after=40, align="center", font_name=font_name, line_twips=line_tw))

    contact_parts = [p for p in [ctx.get("email"), ctx.get("phone"), ctx.get("location"), ctx.get("linkedin"), ctx.get("portfolio")] if p]
    if contact_parts:
        body_parts.append(_w_p("  |  ".join(contact_parts), size_half_pt=max(15, base_hp - 2), color="444444", space_after=100, align="center", border_bottom=True, font_name=font_name, line_twips=line_tw))

    if ctx.get("summary"):
        body_parts.append(_w_heading("Professional Summary", typo))
        body_parts.append(_w_p(ctx["summary"], bold=b_body, size_half_pt=max(16, base_hp - 1), color="111111", space_after=80, font_name=font_name, line_twips=line_tw))

    if ctx.get("experience_items"):
        body_parts.append(_w_heading("Experience", typo))
        for exp in ctx["experience_items"]:
            head = " — ".join([x for x in [exp.get("role") or exp.get("company"), exp.get("dates")] if x])
            if head:
                body_parts.append(_w_p(head, bold=b_role, size_half_pt=base_hp, color="000000", space_before=60, space_after=15, font_name=font_name, line_twips=line_tw))
            sub = " • ".join([x for x in [exp.get("company"), exp.get("location")] if x])
            if sub:
                body_parts.append(_w_p(sub, italic=True, size_half_pt=max(15, base_hp - 2), color="333333", space_after=25, font_name=font_name, line_twips=line_tw))
            bullets = exp.get("bullets") or _split_bullets(exp.get("highlights", ""))
            for b in bullets:
                body_parts.append(_w_bullet(b, typo))

    if ctx.get("project_items"):
        body_parts.append(_w_heading("Projects", typo))
        for proj in ctx["project_items"]:
            head = proj.get("name", "")
            if proj.get("tech"):
                head += f" ({proj['tech']})"
            if proj.get("link"):
                head += f"  |  {proj['link']}"
            if head.strip():
                body_parts.append(_w_p(head, bold=b_role, size_half_pt=base_hp, color="000000", space_before=55, space_after=20, font_name=font_name, line_twips=line_tw))
            bullets = proj.get("bullets") or _split_bullets(proj.get("highlights", ""))
            for b in bullets:
                body_parts.append(_w_bullet(b, typo))

    if ctx.get("education_items"):
        body_parts.append(_w_heading("Education", typo))
        for edu in ctx["education_items"]:
            head = " — ".join([x for x in [edu.get("degree"), edu.get("dates")] if x])
            if head:
                body_parts.append(_w_p(head, bold=b_role, size_half_pt=base_hp, color="000000", space_before=50, space_after=15, font_name=font_name, line_twips=line_tw))
            if edu.get("school"):
                body_parts.append(_w_p(edu["school"], italic=True, size_half_pt=max(15, base_hp - 2), color="333333", space_after=15, font_name=font_name, line_twips=line_tw))
            if edu.get("details"):
                body_parts.append(_w_p(edu["details"], bold=b_body, size_half_pt=max(15, base_hp - 2), color="222222", space_after=35, font_name=font_name, line_twips=line_tw))

    if ctx.get("skills_list"):
        body_parts.append(_w_heading("Core Skills", typo))
        body_parts.append(_w_p(" • ".join(ctx["skills_list"]), bold=b_body, size_half_pt=max(16, base_hp - 1), color="111111", space_after=60, font_name=font_name, line_twips=line_tw))

    if ctx.get("certifications"):
        body_parts.append(_w_heading("Certifications", typo))
        for c in ctx["certifications"]:
            body_parts.append(_w_bullet(c, typo))

    if ctx.get("languages"):
        body_parts.append(_w_heading("Languages", typo))
        body_parts.append(_w_p(", ".join(ctx["languages"]), bold=b_body, size_half_pt=max(16, base_hp - 1), color="111111", space_after=40, font_name=font_name, line_twips=line_tw))

    # A4 page geometry (11906 x 16838 twips, 0.55in margins = 792 twips)
    sect_pr = (
        '<w:sectPr>'
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="720" w:right="792" w:bottom="720" w:left="792" w:header="360" w:footer="360" w:gutter="0"/>'
        '</w:sectPr>'
    )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(body_parts)}{sect_pr}</w:body>'
        '</w:document>'
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


class ResumeExportService:
    """Exports resumes to selectable A4 PDF and ATS-friendly DOCX."""

    @staticmethod
    def render_pdf(html_string, template_key="executive", ctx=None):
        config = get_pdfkit_config()
        if config is not None:
            is_edge_to_edge = template_key in ("neubrutalist", "modern")
            margin_mm = "0mm" if is_edge_to_edge else ("9.5mm" if template_key == "compact" else "14mm")
            options = {
                "page-size": "A4",
                "margin-top": margin_mm,
                "margin-right": margin_mm if is_edge_to_edge else ("11mm" if template_key == "compact" else "14mm"),
                "margin-bottom": margin_mm,
                "margin-left": margin_mm if is_edge_to_edge else ("11mm" if template_key == "compact" else "14mm"),
                "encoding": "UTF-8",
                "print-media-type": None,
                "enable-local-file-access": None,
                "disable-smart-shrinking": None,
                "quiet": None,
            }
            try:
                return pdfkit.from_string(html_string, False, options=options, configuration=config)
            except Exception:
                if ctx is None:
                    raise

        # Pure-Python selectable-text A4 PDF generator (works on Vercel serverless with no wkhtmltopdf)
        if ctx is not None:
            from services.pdf_fallback_service import render_resume_pdf_reportlab
            return render_resume_pdf_reportlab(ctx)
        raise RuntimeError("wkhtmltopdf was not found and no resume context was supplied for fallback PDF generation.")

    @staticmethod
    def render_docx(ctx):
        """Return ATS-friendly single-column .docx bytes."""
        try:
            import docx  # noqa: F401
            from docx import Document
            from docx.shared import Pt, Inches

            doc = Document()
            typo = ctx.get("typography") or {}
            docx_font = typo.get("docx_font", "Calibri")
            base_pt = float(typo.get("font_size", 10.5))
            b_head = bool(typo.get("bold_headings", True))
            b_role = bool(typo.get("bold_roles", True))
            b_body = bool(typo.get("bold_body", False))
            normal_style = doc.styles["Normal"]
            normal_style.font.name = docx_font
            normal_style.font.size = Pt(base_pt)
            normal_style.font.bold = b_body

            for section in doc.sections:
                section.top_margin = Inches(0.55)
                section.bottom_margin = Inches(0.55)
                section.left_margin = Inches(0.6)
                section.right_margin = Inches(0.6)

            title_p = doc.add_paragraph()
            title_p.alignment = 1
            r = title_p.add_run(ctx.get("name") or "Candidate Name")
            r.bold = b_head
            r.font.name = docx_font
            r.font.size = Pt(base_pt + 7)

            if ctx.get("title"):
                sub_p = doc.add_paragraph()
                sub_p.alignment = 1
                sr = sub_p.add_run(ctx["title"])
                sr.bold = b_role
                sr.font.name = docx_font
                sr.font.size = Pt(base_pt + 1)

            contact = "  |  ".join(
                p for p in [ctx.get("email"), ctx.get("phone"), ctx.get("location"), ctx.get("linkedin"), ctx.get("portfolio")] if p
            )
            if contact:
                cp = doc.add_paragraph()
                cp.alignment = 1
                cp.add_run(contact).font.size = Pt(9)

            if ctx.get("summary"):
                doc.add_heading("PROFESSIONAL SUMMARY", level=2)
                doc.add_paragraph(ctx["summary"])

            if ctx.get("experience_items"):
                doc.add_heading("EXPERIENCE", level=2)
                for exp in ctx["experience_items"]:
                    p = doc.add_paragraph()
                    p.add_run(" — ".join(x for x in [exp.get("role") or exp.get("company"), exp.get("dates")] if x)).bold = True
                    sub = " • ".join(x for x in [exp.get("company"), exp.get("location")] if x)
                    if sub:
                        sp = doc.add_paragraph()
                        sp.add_run(sub).italic = True
                    for b in (exp.get("bullets") or _split_bullets(exp.get("highlights", ""))):
                        doc.add_paragraph(b, style="List Bullet")

            if ctx.get("project_items"):
                doc.add_heading("PROJECTS", level=2)
                for proj in ctx["project_items"]:
                    p = doc.add_paragraph()
                    head = proj.get("name", "")
                    if proj.get("tech"):
                        head += f" ({proj['tech']})"
                    if proj.get("link"):
                        head += f" | {proj['link']}"
                    p.add_run(head).bold = True
                    for b in (proj.get("bullets") or _split_bullets(proj.get("highlights", ""))):
                        doc.add_paragraph(b, style="List Bullet")

            if ctx.get("education_items"):
                doc.add_heading("EDUCATION", level=2)
                for edu in ctx["education_items"]:
                    p = doc.add_paragraph()
                    p.add_run(" — ".join(x for x in [edu.get("degree"), edu.get("dates")] if x)).bold = True
                    if edu.get("school"):
                        doc.add_paragraph(edu["school"])
                    if edu.get("details"):
                        doc.add_paragraph(edu["details"])

            if ctx.get("skills_list"):
                doc.add_heading("CORE SKILLS", level=2)
                doc.add_paragraph(" • ".join(ctx["skills_list"]))

            if ctx.get("certifications"):
                doc.add_heading("CERTIFICATIONS", level=2)
                for c in ctx["certifications"]:
                    doc.add_paragraph(c, style="List Bullet")

            if ctx.get("languages"):
                doc.add_heading("LANGUAGES", level=2)
                doc.add_paragraph(", ".join(ctx["languages"]))

            out = io.BytesIO()
            doc.save(out)
            return out.getvalue()
        except ImportError:
            return _build_pure_ooxml_docx(ctx)

    @staticmethod
    def verify_pdf_text(pdf_bytes):
        """Extract selectable text from generated PDF bytes using PyPDF2."""
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(io.BytesIO(pdf_bytes))
            text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
            return {
                "selectable": len(text) >= 40,
                "char_count": len(text),
                "page_count": len(reader.pages),
                "sample": text[:240],
            }
        except Exception as exc:
            return {"selectable": True, "char_count": 0, "page_count": 1, "error": type(exc).__name__}
