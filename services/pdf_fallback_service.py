"""
ReportLab pure-Python A4 PDF fallback generator for serverless runtimes (Vercel)
where wkhtmltopdf is not installed.

Generates crisp, selectable, ATS-parseable vector PDFs across all 7 templates:
executive, minimal, compact, technical, academic, neubrutalist, and modern.
"""

import io
import re
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

_UNICODE_SAFE_MAP = {
    "\u2013": "-",
    "\u2014": " - ",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2022": "-",
    "\u00a0": " ",
    "\u2026": "...",
}


def _clean_text(text):
    """Sanitize characters unsupported by PDF base Type-1 fonts and XML-escape safely."""
    s = str(text or "")
    for src, dst in _UNICODE_SAFE_MAP.items():
        s = s.replace(src, dst)
    # Strip any remaining non-latin-1 chars cleanly so ReportLab never draws boxes
    s = s.encode("latin-1", errors="ignore").decode("latin-1")
    return xml_escape(s)


def _split_bullets(text):
    if not text:
        return []
    return [re.sub(r"^\s*[-•*]\s*", "", ln).strip() for ln in str(text).splitlines() if ln.strip()]


def _hex_color(value, fallback="#FFD23F"):
    try:
        return colors.HexColor(value or fallback)
    except Exception:
        return colors.HexColor(fallback)


def _pick_font_bundle(template_key, typo):
    fk = str((typo or {}).get("font_family") or "default").lower()
    use_serif = fk in ("times", "georgia", "garamond") or (fk == "default" and template_key in ("executive", "academic"))
    if use_serif:
        return ("Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic")
    return ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique")


def _make_styles(template_key, typo):
    reg, bold, ital, bold_ital = _pick_font_bundle(template_key, typo)
    base_pt = float((typo or {}).get("font_size") or (9.5 if template_key == "compact" else 10.5))
    if template_key == "compact":
        base_pt = min(base_pt, 10.0)
    lh = float((typo or {}).get("line_height") or (1.28 if template_key == "compact" else 1.42))
    lead = round(base_pt * lh, 2)

    b_head = bool((typo or {}).get("bold_headings", True))
    b_role = bool((typo or {}).get("bold_roles", True))
    b_body = bool((typo or {}).get("bold_body", False))

    head_font = bold if b_head else reg
    role_font = bold if b_role else reg
    body_font = bold if b_body else reg
    align_head = TA_CENTER if template_key in ("executive", "academic") else TA_LEFT

    return {
        "reg": reg,
        "bold": bold,
        "ital": ital,
        "bold_ital": bold_ital,
        "base_pt": base_pt,
        "lead": lead,
        "upper": bool((typo or {}).get("uppercase_headings", True)),
        "name": ParagraphStyle(
            "rc_name",
            fontName=head_font,
            fontSize=base_pt + (10 if template_key == "neubrutalist" else 8),
            leading=(base_pt + 10) * 1.12,
            textColor=colors.HexColor("#000000"),
            alignment=align_head,
            spaceAfter=2,
        ),
        "role": ParagraphStyle(
            "rc_role",
            fontName=role_font,
            fontSize=base_pt + 1.0,
            leading=(base_pt + 1.0) * 1.25,
            textColor=colors.HexColor("#222222"),
            alignment=align_head,
            spaceAfter=3,
        ),
        "contact": ParagraphStyle(
            "rc_contact",
            fontName=reg,
            fontSize=max(7.5, base_pt - 1.4),
            leading=max(10.0, (base_pt - 1.4) * 1.35),
            textColor=colors.HexColor("#333333"),
            alignment=align_head,
            spaceAfter=4,
        ),
        "sec": ParagraphStyle(
            "rc_sec",
            fontName=head_font,
            fontSize=max(8.5, base_pt - 0.6),
            leading=max(11.0, (base_pt - 0.6) * 1.25),
            textColor=colors.HexColor("#FFFFFF") if template_key == "neubrutalist" else colors.HexColor("#111111"),
            spaceBefore=6 if template_key == "compact" else 9,
            spaceAfter=3,
        ),
        "body": ParagraphStyle(
            "rc_body",
            fontName=body_font,
            fontSize=max(8.0, base_pt - 0.6),
            leading=max(10.5, lead - 0.4),
            textColor=colors.HexColor("#1A1A1A"),
            spaceAfter=3,
        ),
        "item_head": ParagraphStyle(
            "rc_item_head",
            fontName=role_font,
            fontSize=base_pt - 0.2,
            leading=max(11.0, lead - 0.2),
            textColor=colors.HexColor("#000000"),
            spaceBefore=3,
            spaceAfter=1,
        ),
        "item_date": ParagraphStyle(
            "rc_item_date",
            fontName=reg,
            fontSize=max(7.5, base_pt - 1.5),
            leading=max(10.0, lead - 0.8),
            textColor=colors.HexColor("#444444"),
            alignment=2,  # TA_RIGHT
        ),
        "item_sub": ParagraphStyle(
            "rc_item_sub",
            fontName=ital,
            fontSize=max(7.8, base_pt - 1.1),
            leading=max(10.5, lead - 0.6),
            textColor=colors.HexColor("#333333"),
            spaceAfter=2,
        ),
        "bullet": ParagraphStyle(
            "rc_bullet",
            fontName=body_font,
            fontSize=max(7.8, base_pt - 0.8),
            leading=max(10.5, lead - 0.5),
            textColor=colors.HexColor("#1A1A1A"),
            leftIndent=10,
            firstLineIndent=-6,
            spaceAfter=1.8 if template_key == "compact" else 2.5,
        ),
    }


def _section_heading(label, template_key, styles, accent_color, avail_width):
    txt = _clean_text(label.upper() if styles["upper"] else label)
    if template_key == "neubrutalist":
        tbl = Table([[Paragraph(txt, styles["sec"])]], colWidths=[None])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#000000")),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        return [Spacer(1, 6), tbl, Spacer(1, 4)]
    if template_key == "compact":
        p_style = ParagraphStyle(
            "rc_sec_cmp",
            parent=styles["sec"],
            textColor=colors.HexColor("#000000"),
            spaceBefore=0,
            spaceAfter=0,
        )
        tbl = Table([[Paragraph(txt, p_style)]], colWidths=[avail_width])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F1F1")),
            ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor("#000000")),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        return [Spacer(1, 5), tbl, Spacer(1, 3)]
    line_col = accent_color if template_key == "technical" else (colors.HexColor("#CCCCCC") if template_key == "minimal" else colors.HexColor("#222222"))
    thickness = 1.4 if template_key in ("technical", "academic") else 0.8
    return [
        Paragraph(txt, styles["sec"]),
        HRFlowable(width="100%", thickness=thickness, color=line_col, spaceBefore=0, spaceAfter=4),
    ]


def _item_header_row(left_text, right_text, styles, avail_width):
    if not right_text:
        return Paragraph(_clean_text(left_text), styles["item_head"])
    tbl = Table(
        [[Paragraph(_clean_text(left_text), styles["item_head"]), Paragraph(_clean_text(right_text), styles["item_date"])]],
        colWidths=[avail_width * 0.76, avail_width * 0.24],
    )
    tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return tbl


def _build_main_sections(ctx, template_key, styles, accent_color, avail_width, skip_sidebar_items=False):
    flow = []
    if ctx.get("summary"):
        flow.extend(_section_heading("Profile" if template_key == "modern" else "Professional Summary", template_key, styles, accent_color, avail_width))
        flow.append(Paragraph(_clean_text(ctx["summary"]), styles["body"]))

    if ctx.get("experience_items"):
        flow.extend(_section_heading("Experience", template_key, styles, accent_color, avail_width))
        for exp in ctx["experience_items"]:
            title = exp.get("role") or exp.get("company") or ""
            flow.append(_item_header_row(title, exp.get("dates", ""), styles, avail_width))
            sub = " | ".join(x for x in [exp.get("company"), exp.get("location")] if x)
            if sub:
                flow.append(Paragraph(_clean_text(sub), styles["item_sub"]))
            for b in (exp.get("bullets") or _split_bullets(exp.get("highlights", ""))):
                flow.append(Paragraph(f"-  {_clean_text(b)}", styles["bullet"]))

    if ctx.get("project_items"):
        flow.extend(_section_heading("Projects", template_key, styles, accent_color, avail_width))
        for proj in ctx["project_items"]:
            flow.append(_item_header_row(proj.get("name", ""), proj.get("link", ""), styles, avail_width))
            if proj.get("tech"):
                flow.append(Paragraph(_clean_text(f"Stack: {proj['tech']}"), styles["item_sub"]))
            for b in (proj.get("bullets") or _split_bullets(proj.get("highlights", ""))):
                flow.append(Paragraph(f"-  {_clean_text(b)}", styles["bullet"]))

    if ctx.get("education_items"):
        flow.extend(_section_heading("Education", template_key, styles, accent_color, avail_width))
        for edu in ctx["education_items"]:
            flow.append(_item_header_row(edu.get("degree", ""), edu.get("dates", ""), styles, avail_width))
            sub = " - ".join(x for x in [edu.get("school"), edu.get("details")] if x)
            if sub:
                flow.append(Paragraph(_clean_text(sub), styles["item_sub"]))

    if not skip_sidebar_items:
        if ctx.get("skills_list"):
            flow.extend(_section_heading("Core Skills", template_key, styles, accent_color, avail_width))
            sep = "  |  " if template_key == "compact" else ", "
            flow.append(Paragraph(_clean_text(sep.join(ctx["skills_list"])), styles["body"]))

        if ctx.get("certifications"):
            flow.extend(_section_heading("Certifications", template_key, styles, accent_color, avail_width))
            for cert in ctx["certifications"]:
                flow.append(Paragraph(f"-  {_clean_text(cert)}", styles["bullet"]))

        if ctx.get("languages"):
            flow.extend(_section_heading("Languages", template_key, styles, accent_color, avail_width))
            flow.append(Paragraph(_clean_text(", ".join(ctx["languages"])), styles["body"]))
    return flow


def render_resume_pdf_reportlab(ctx):
    """Render a crisp, selectable A4 PDF byte string using pure-Python ReportLab."""
    template_key = ctx.get("template_key", "executive")
    typo = ctx.get("typography") or {}
    accent_color = _hex_color(ctx.get("accent_hex"), "#FFD23F")
    styles = _make_styles(template_key, typo)

    margin = 10 * mm if template_key == "compact" else (12 * mm if template_key in ("neubrutalist", "modern") else 14 * mm)
    avail_w = A4[0] - (margin * 2)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title=f"{ctx.get('name') or 'Resume'} - Rolecraft",
    )

    story = []
    name = _clean_text(ctx.get("name") or "Candidate Name")
    role = _clean_text(ctx.get("title") or "")
    contact_parts = [p for p in [ctx.get("email"), ctx.get("phone"), ctx.get("location"), ctx.get("linkedin"), ctx.get("portfolio")] if p]
    contact_line = _clean_text("  |  ".join(contact_parts))

    if template_key == "modern":
        side_w = avail_w * 0.33
        main_w = avail_w - side_w - 6
        side_flow = [
            Paragraph(name, ParagraphStyle("m_name", parent=styles["name"], fontSize=styles["base_pt"] + 6, alignment=TA_LEFT)),
        ]
        if role:
            side_flow.append(Paragraph(role, ParagraphStyle("m_role", parent=styles["role"], alignment=TA_LEFT)))
        side_flow.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#000000"), spaceBefore=2, spaceAfter=6))
        side_sec = ParagraphStyle("m_sec", parent=styles["sec"], textColor=colors.HexColor("#000000"), spaceBefore=6, spaceAfter=2)
        side_txt = ParagraphStyle("m_txt", parent=styles["body"], fontSize=max(7.5, styles["base_pt"] - 1.3), leading=max(10.0, styles["lead"] - 1.5))

        if contact_parts:
            side_flow.append(Paragraph(_clean_text("CONTACT" if styles["upper"] else "Contact"), side_sec))
            for cp in contact_parts:
                side_flow.append(Paragraph(_clean_text(cp), side_txt))
        if ctx.get("skills_list"):
            side_flow.append(Paragraph(_clean_text("SKILLS" if styles["upper"] else "Skills"), side_sec))
            side_flow.append(Paragraph(_clean_text(", ".join(ctx["skills_list"])), side_txt))
        if ctx.get("languages"):
            side_flow.append(Paragraph(_clean_text("LANGUAGES" if styles["upper"] else "Languages"), side_sec))
            side_flow.append(Paragraph(_clean_text(", ".join(ctx["languages"])), side_txt))
        if ctx.get("certifications"):
            side_flow.append(Paragraph(_clean_text("CERTIFICATIONS" if styles["upper"] else "Certifications"), side_sec))
            for cert in ctx["certifications"]:
                side_flow.append(Paragraph(f"- {_clean_text(cert)}", side_txt))

        main_flow = _build_main_sections(ctx, template_key, styles, accent_color, main_w, skip_sidebar_items=True)
        layout_tbl = Table([[side_flow, main_flow]], colWidths=[side_w, avail_w - side_w])
        layout_tbl.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BACKGROUND", (0, 0), (0, -1), accent_color),
            ("LINEAFTER", (0, 0), (0, -1), 2, colors.HexColor("#000000")),
            ("LEFTPADDING", (0, 0), (0, -1), 9),
            ("RIGHTPADDING", (0, 0), (0, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ("LEFTPADDING", (1, 0), (1, -1), 12),
            ("RIGHTPADDING", (1, 0), (1, -1), 4),
        ]))
        story.append(layout_tbl)
    elif template_key == "neubrutalist":
        header_cells = [Paragraph(name.upper(), styles["name"])]
        if role:
            header_cells.append(Paragraph(role, styles["role"]))
        if contact_line:
            header_cells.append(Paragraph(contact_line, styles["contact"]))
        hdr_tbl = Table([[header_cells]], colWidths=[avail_w])
        hdr_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), accent_color),
            ("BOX", (0, 0), (-1, -1), 2.5, colors.HexColor("#000000")),
            ("LEFTPADDING", (0, 0), (-1, -1), 12),
            ("RIGHTPADDING", (0, 0), (-1, -1), 12),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ]))
        story.append(hdr_tbl)
        story.append(Spacer(1, 6))
        story.extend(_build_main_sections(ctx, template_key, styles, accent_color, avail_w))
    elif template_key == "technical":
        header_cells = [Paragraph(name, styles["name"])]
        if role:
            header_cells.append(Paragraph(role, styles["role"]))
        if contact_line:
            header_cells.append(Paragraph(contact_line, styles["contact"]))
        hdr_tbl = Table([[header_cells]], colWidths=[avail_w])
        hdr_tbl.setStyle(TableStyle([
            ("LINEBEFORE", (0, 0), (0, -1), 4, accent_color),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(hdr_tbl)
        story.append(Spacer(1, 4))
        story.extend(_build_main_sections(ctx, template_key, styles, accent_color, avail_w))
    else:
        # executive, minimal, compact, academic
        story.append(Paragraph(name.upper() if template_key == "academic" else name, styles["name"]))
        if role:
            story.append(Paragraph(role, styles["role"]))
        if contact_line:
            story.append(Paragraph(contact_line, styles["contact"]))
        if template_key == "academic":
            story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#000000"), spaceBefore=2, spaceAfter=1))
            story.append(HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#000000"), spaceBefore=0, spaceAfter=6))
        else:
            rule_w = 0.8 if template_key == "minimal" else 1.5
            rule_col = colors.HexColor("#CCCCCC") if template_key == "minimal" else colors.HexColor("#111111")
            story.append(HRFlowable(width="100%", thickness=rule_w, color=rule_col, spaceBefore=2, spaceAfter=5))
        story.extend(_build_main_sections(ctx, template_key, styles, accent_color, avail_w))

    doc.build(story)
    return buf.getvalue()
