"""DOCX and PDF files of a tailored resume, in the agency template.

The template: the consultant's name, title and location, then Summary, Skills, Experience,
Projects, Education and Certifications, with the agency's name at the top and the presenting
recruiter in the footer. The consultant's own phone and email are left off: vendors reach the
consultant through the agency. Pieces the recruiter hid are left out.

render_tailored_resume() works in any tenant session (the API download, and BS5's email task
and Chrome extension, which attach the approved file).
"""

import io
import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.modules.auth.models import Agency, User
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.preparation.models import TailoredResume, TailoringStatus

Format = Literal["docx", "pdf"]
CONTENT_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}
ACCENT = "1F3A5F"
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@dataclass(frozen=True, slots=True)
class RenderedFile:
    filename: str
    content_type: str
    data: bytes


@dataclass(frozen=True)
class Presenter:
    agency: str
    name: str | None
    email: str | None

    @property
    def footer(self) -> str:
        parts = [f"Presented by {self.name}" if self.name else "Presented", self.email, self.agency]
        return " · ".join(part for part in parts if part)


def month(value: str | None) -> str:
    """'2020-03' -> 'Mar 2020', '2020' -> '2020'."""
    if not value:
        return ""
    year, _, number = value.partition("-")
    if number.isdigit() and 1 <= int(number) <= 12:
        return f"{_MONTHS[int(number) - 1]} {year}"
    return year


def dates(entry: dict[str, Any]) -> str:
    start = month(entry.get("start_date"))
    end = "Present" if entry.get("is_current") else month(entry.get("end_date"))
    return " – ".join(part for part in (start, end) if part)


def _visible(items: list[dict[str, Any]], hidden: set[str]) -> list[dict[str, Any]]:
    return [item for item in items if item["id"] not in hidden]


def education_line(entry: dict[str, Any]) -> str:
    degree = ", ".join(part for part in (entry.get("degree"), entry.get("field_of_study")) if part)
    school = entry.get("institution")
    year = entry.get("end_year")
    return " · ".join(str(part) for part in (degree, school, year) if part)


def certification_line(entry: dict[str, Any]) -> str:
    return " · ".join(
        str(part) for part in (entry.get("name"), entry.get("issuer"), entry.get("year")) if part
    )


def sections(content: dict[str, Any]) -> list[tuple[str, list[Any]]]:
    """(heading, items) in template order; empty sections are left out. Items are strings,
    except experience and projects, which are dicts with their visible bullets."""
    hidden = set(content.get("hidden") or [])
    experience = []
    for entry in content.get("experience") or []:
        env = entry.get("environment")
        experience.append(
            {
                "heading": " — ".join(p for p in (entry.get("title"), entry.get("company")) if p),
                "meta": " · ".join(p for p in (entry.get("location"), dates(entry)) if p),
                "bullets": [b["text"] for b in _visible(entry["bullets"], hidden)],
                "environment": env["text"] if env and env["id"] not in hidden else None,
            }
        )
    projects = [
        {
            "heading": entry.get("name") or "",
            "meta": "",
            "bullets": [b["text"] for b in _visible(entry["bullets"], hidden)],
            "environment": None,
        }
        for entry in content.get("projects") or []
        if entry["id"] not in hidden
    ]
    result: list[tuple[str, list[Any]]] = [
        ("Summary", [" ".join(item["text"] for item in content.get("summary") or [])]),
        ("Skills", [", ".join(content.get("skills") or [])]),
        ("Experience", experience),
        ("Projects", projects),
        ("Education", [education_line(e) for e in content.get("education") or []]),
        ("Certifications", [certification_line(c) for c in content.get("certifications") or []]),
    ]
    return [(title, [i for i in items if i]) for title, items in result if any(items)]


# --- DOCX -----------------------------------------------------------------------------------


def _docx_heading(doc: Any, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(10)
    paragraph.paragraph_format.space_after = Pt(2)
    run = paragraph.add_run(text.upper())
    run.bold = True
    run.font.size = Pt(10.5)
    run.font.color.rgb = RGBColor.from_string(ACCENT)


def render_docx(content: dict[str, Any], presenter: Presenter) -> bytes:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10)
    section = doc.sections[0]
    section.header.paragraphs[0].text = presenter.agency
    section.header.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    section.footer.paragraphs[0].text = presenter.footer
    section.footer.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

    header = content.get("header") or {}
    name = doc.add_paragraph()
    run = name.add_run(header.get("name") or "")
    run.bold = True
    run.font.size = Pt(18)
    run.font.color.rgb = RGBColor.from_string(ACCENT)
    subtitle = " · ".join(part for part in (header.get("title"), header.get("location")) if part)
    if subtitle:
        doc.add_paragraph(subtitle)

    for title, items in sections(content):
        _docx_heading(doc, title)
        for item in items:
            if isinstance(item, str):
                doc.add_paragraph(item)
                continue
            if item["heading"]:
                paragraph = doc.add_paragraph()
                paragraph.paragraph_format.space_before = Pt(6)
                paragraph.add_run(item["heading"]).bold = True
            if item["meta"]:
                doc.add_paragraph().add_run(item["meta"]).italic = True
            for bullet in item["bullets"]:
                doc.add_paragraph(bullet, style="List Bullet")
            if item["environment"]:
                paragraph = doc.add_paragraph()
                paragraph.add_run("Environment: ").bold = True
                paragraph.add_run(item["environment"])
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


# --- PDF ------------------------------------------------------------------------------------


def render_pdf(content: dict[str, Any], presenter: Presenter) -> bytes:
    accent = colors.HexColor(f"#{ACCENT}")
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=12.5)
    name = ParagraphStyle("name", parent=body, fontName="Helvetica-Bold", fontSize=17,
                          leading=21, textColor=accent)  # fmt: skip
    heading = ParagraphStyle("heading", parent=body, fontName="Helvetica-Bold", fontSize=10.5,
                             textColor=accent, spaceBefore=9, spaceAfter=3)  # fmt: skip
    role = ParagraphStyle("role", parent=body, fontName="Helvetica-Bold", spaceBefore=5)
    meta = ParagraphStyle("meta", parent=body, fontName="Helvetica-Oblique")

    def text(value: str) -> str:
        return escape(value)

    header = content.get("header") or {}
    story: list[Any] = [Paragraph(text(header.get("name") or ""), name)]
    subtitle = " · ".join(part for part in (header.get("title"), header.get("location")) if part)
    if subtitle:
        story.append(Paragraph(text(subtitle), body))
    for title, items in sections(content):
        story.append(Paragraph(text(title.upper()), heading))
        for item in items:
            if isinstance(item, str):
                story.append(Paragraph(text(item), body))
                continue
            if item["heading"]:
                story.append(Paragraph(text(item["heading"]), role))
            if item["meta"]:
                story.append(Paragraph(text(item["meta"]), meta))
            if item["bullets"]:
                bullets = [
                    ListItem(Paragraph(text(b), body), leftIndent=12) for b in item["bullets"]
                ]
                story.append(ListFlowable(bullets, bulletType="bullet", start="•", leftIndent=12))
            if item["environment"]:
                story.append(Paragraph(f"<b>Environment:</b> {text(item['environment'])}", body))
        story.append(Spacer(1, 2))

    def decorate(canvas: Any, document: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.drawRightString(letter[0] - 0.75 * inch, letter[1] - 0.5 * inch, presenter.agency)
        canvas.drawCentredString(letter[0] / 2, 0.45 * inch, presenter.footer)
        canvas.restoreState()

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        title=f"{header.get('name') or 'Resume'}",
        author=presenter.agency,
        invariant=1,
    )
    document.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()


# --- Files ----------------------------------------------------------------------------------


def filename(candidate_name: str, job_title: str | None, fmt: Format) -> str:
    stem = " - ".join(part for part in (candidate_name, job_title) if part)
    stem = re.sub(r"[^A-Za-z0-9 .,&()'-]+", " ", stem)
    return f"{' '.join(stem.split())[:150] or 'Resume'}.{fmt}"


def render_tailored_resume(
    db: Session, tailored_resume_id: uuid.UUID, fmt: Format, *, require_approved: bool = True
) -> RenderedFile:
    """The tailored resume as a file. The presenter is whoever approved it (for a draft
    preview, whoever asked for the tailoring)."""
    if fmt not in CONTENT_TYPES:
        raise ValueError(f"unknown format {fmt!r}")
    tailored = db.get(TailoredResume, tailored_resume_id)
    if tailored is None:
        raise NotFoundError("Tailored resume not found.")
    if require_approved and tailored.status is not TailoringStatus.APPROVED:
        raise ConflictError("This tailored resume isn't approved yet.")
    if tailored.status in (TailoringStatus.GENERATING, TailoringStatus.FAILED):
        raise ConflictError("This tailored resume isn't ready.")
    agency = db.get(Agency, tailored.agency_id)
    user_id = tailored.approved_by_user_id or tailored.created_by_user_id
    user = db.get(User, user_id) if user_id else None
    presenter = Presenter(
        agency=agency.name if agency else "", name=user.name if user else None,
        email=user.email if user else None,
    )  # fmt: skip
    candidate = db.get(Candidate, tailored.candidate_id)
    job = db.get(JobOrder, tailored.job_id)
    renderer = render_docx if fmt == "docx" else render_pdf
    return RenderedFile(
        filename=filename(
            candidate.full_name if candidate else "Resume", job.title if job else None, fmt
        ),
        content_type=CONTENT_TYPES[fmt],
        data=renderer(tailored.content, presenter),
    )
