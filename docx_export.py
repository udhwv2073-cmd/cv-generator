"""تصدير السيرة الذاتية إلى ملف Word (.docx) بسيط يدعم العربية و RTL."""

from __future__ import annotations

import io

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

import cv_service

FONT_NAME = "Segoe UI"
TEXT_COLOR = RGBColor(0x2D, 0x37, 0x48)
MUTED_COLOR = RGBColor(0x4A, 0x55, 0x68)

# ترتيب عناصر pPr وفق مخطط Word، لضمان ملف صالح تماماً.
_PPR_AFTER_BIDI = (
    "w:adjustRightInd",
    "w:snapToGrid",
    "w:spacing",
    "w:ind",
    "w:contextualSpacing",
    "w:mirrorIndents",
    "w:suppressOverlap",
    "w:jc",
    "w:textDirection",
    "w:textAlignment",
    "w:textboxTightWrap",
    "w:outlineLvl",
    "w:divId",
    "w:cnfStyle",
    "w:rPr",
    "w:sectPr",
    "w:pPrChange",
)
_PPR_AFTER_PBDR = (
    "w:shd",
    "w:tabs",
    "w:suppressAutoHyphens",
    "w:kinsoku",
    "w:wordWrap",
    "w:overflowPunct",
    "w:topLinePunct",
    "w:autoSpaceDE",
    "w:autoSpaceDN",
    "w:bidi",
    *_PPR_AFTER_BIDI,
)


def _rtl_paragraph(document, text: str = "", *, size: float = 10.5, bold: bool = False,
                   color: RGBColor | None = None, space_after: float = 2,
                   align=WD_ALIGN_PARAGRAPH.RIGHT):
    paragraph = document.add_paragraph()
    paragraph_properties = paragraph._p.get_or_add_pPr()
    paragraph_properties.append(OxmlElement("w:bidi"))

    paragraph.alignment = align
    paragraph.paragraph_format.space_after = Pt(space_after)
    paragraph.paragraph_format.line_spacing = 1.15

    run = paragraph.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = FONT_NAME
    run.font.color.rgb = color or TEXT_COLOR

    run_properties = run._element.get_or_add_rPr()
    fonts = run_properties.get_or_add_rFonts()
    fonts.set(qn("w:ascii"), FONT_NAME)
    fonts.set(qn("w:hAnsi"), FONT_NAME)
    fonts.set(qn("w:cs"), FONT_NAME)
    rtl = OxmlElement("w:rtl")
    run_properties.append(rtl)
    return paragraph


def _section_title(document, title: str, color: str):
    paragraph = _rtl_paragraph(
        document,
        title,
        size=13,
        bold=True,
        color=RGBColor.from_string(color.lstrip("#").upper()),
        space_after=4,
    )
    properties = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "2")
    bottom.set(qn("w:color"), color.lstrip("#").upper())
    borders.append(bottom)
    properties.insert_element_before(borders, *_PPR_AFTER_PBDR)


def _has_items(data: dict, key: str) -> bool:
    return bool(data.get(key))


def _add_summary(document, data: dict, color: str):
    if not data.get("summary"):
        return
    _section_title(document, "الملخص المهني", color)
    _rtl_paragraph(document, str(data["summary"]), space_after=8)


def _add_skills(document, data: dict, color: str):
    skills = data.get("skills") or []
    if not skills:
        return
    _section_title(document, "المهارات", color)
    _rtl_paragraph(document, " • ".join(str(skill) for skill in skills), space_after=8)


def _add_experience(document, data: dict, color: str):
    experience = data.get("experience") or []
    if not experience:
        return
    _section_title(document, "الخبرات العملية", color)
    for exp in experience:
        company = str(exp.get("company") or "").strip()
        role = str(exp.get("role") or "").strip()
        period = str(exp.get("period") or exp.get("years") or "").strip()
        heading = " - ".join(part for part in (company, role) if part)
        if heading:
            _rtl_paragraph(document, heading, size=11, bold=True, space_after=1)
        if period:
            _rtl_paragraph(document, period, size=9.5, color=MUTED_COLOR, space_after=2)
        if exp.get("description"):
            _rtl_paragraph(document, str(exp["description"]), space_after=6)
        else:
            document.paragraphs[-1].paragraph_format.space_after = Pt(6)


def _add_projects(document, data: dict, color: str):
    projects = data.get("projects") or []
    if not projects:
        return
    _section_title(document, "المشاريع", color)
    for project in projects:
        title = str(project.get("title") or "").strip()
        if title:
            _rtl_paragraph(document, title, size=11, bold=True, space_after=1)
        if project.get("description"):
            _rtl_paragraph(document, str(project["description"]), space_after=2)
        if project.get("url"):
            _rtl_paragraph(document, str(project["url"]), size=9, color=MUTED_COLOR, space_after=6)


def _add_education(document, data: dict, color: str):
    education = data.get("education") or []
    if not education:
        return
    _section_title(document, "التعليم", color)
    for item in education:
        institution = str(item.get("institution") or "").strip()
        degree = str(item.get("degree") or "").strip()
        field = str(item.get("field") or "").strip()
        years = str(item.get("years") or "").strip()
        heading = " - ".join(part for part in (institution, degree, field) if part)
        if heading:
            _rtl_paragraph(document, heading, size=11, bold=True, space_after=1)
        if years:
            _rtl_paragraph(document, years, size=9.5, color=MUTED_COLOR, space_after=2)
        if item.get("description"):
            _rtl_paragraph(document, str(item["description"]), space_after=6)
        else:
            document.paragraphs[-1].paragraph_format.space_after = Pt(6)


def _add_certificates(document, data: dict, color: str):
    certificates = data.get("certificates") or []
    if not certificates:
        return
    _section_title(document, "الشهادات", color)
    for certificate in certificates:
        name = str(certificate.get("name") or "").strip()
        issuer = str(certificate.get("issuer") or "").strip()
        year = str(certificate.get("year") or "").strip()
        heading = " - ".join(part for part in (name, issuer, year) if part)
        if heading:
            _rtl_paragraph(document, heading, space_after=2)
        if certificate.get("url"):
            _rtl_paragraph(document, str(certificate["url"]), size=9, color=MUTED_COLOR, space_after=4)


def _add_languages(document, data: dict, color: str):
    languages = data.get("languages") or []
    if not languages:
        return
    _section_title(document, "اللغات", color)
    for language in languages:
        name = str(language.get("name") or "").strip()
        level = str(language.get("level") or "").strip()
        if name:
            _rtl_paragraph(document, f"{name}: {level}" if level else name, space_after=2)


def _add_links(document, data: dict, color: str):
    links = data.get("links") or []
    if not links:
        return
    _section_title(document, "الروابط", color)
    for link in links:
        label = str(link.get("label") or "").strip()
        url = str(link.get("url") or "").strip()
        if label and url:
            _rtl_paragraph(document, f"{label}: {url}", size=9.5, space_after=2)
        elif url:
            _rtl_paragraph(document, url, size=9.5, space_after=2)


_SECTION_RENDERERS = {
    "summary": _add_summary,
    "skills": _add_skills,
    "experience": _add_experience,
    "projects": _add_projects,
    "education": _add_education,
    "certificates": _add_certificates,
    "languages": _add_languages,
    "links": _add_links,
}


def build_docx(data: dict) -> bytes:
    """يبني ملف DOCX في الذاكرة ويعيد وحدات البايت."""
    normalized = cv_service.normalize_cv_data(data, strict=False)
    document = Document()

    section = document.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(1.6)
    section.bottom_margin = Cm(1.6)
    section.left_margin = Cm(1.8)
    section.right_margin = Cm(1.8)

    normal_style = document.styles["Normal"]
    normal_style.font.name = FONT_NAME
    normal_style.font.size = Pt(10.5)
    normal_style.font.color.rgb = TEXT_COLOR
    normal_rpr = normal_style.element.get_or_add_rPr()
    normal_fonts = normal_rpr.get_or_add_rFonts()
    normal_fonts.set(qn("w:cs"), FONT_NAME)

    name = str(normalized.get("name") or "").strip()
    job_title = str(normalized.get("job_title") or "").strip()
    email = str(normalized.get("email") or "").strip()
    phone = str(normalized.get("phone") or "").strip()

    if name:
        _rtl_paragraph(document, name, size=20, bold=True, space_after=1)
    if job_title:
        _rtl_paragraph(document, job_title, size=12, color=MUTED_COLOR, space_after=3)
    contact = " | ".join(part for part in (email, phone) if part)
    if contact:
        _rtl_paragraph(document, contact, size=9.5, color=MUTED_COLOR, space_after=8)

    color = str(normalized.get("primary_color") or cv_service.DEFAULT_COLOR)
    order = normalized.get("section_order") or list(cv_service.DEFAULT_SECTION_ORDER)
    for key in order:
        renderer = _SECTION_RENDERERS.get(key)
        if renderer is not None:
            renderer(document, normalized, color)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
