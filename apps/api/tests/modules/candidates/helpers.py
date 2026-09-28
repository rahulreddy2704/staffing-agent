"""Builders for candidate tests: parse results, resume files that contain them, uploads."""

import io
from typing import Any

from docx import Document
from fastapi.testclient import TestClient

from app.modules.candidates.parsing import (
    ParsedEducation,
    ParsedJob,
    ParsedLocation,
    ParsedResume,
)
from tests.fakes import FakeLLM
from tests.support import API, Account

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def parsed_resume(full_name: str = "Jane Doe", **overrides: Any) -> ParsedResume:
    first = full_name.split()[0].lower()
    # A distinct fictional number per person (Jane Doe gets 555-0142), so people don't merge.
    suffix = 42 if full_name == "Jane Doe" else sum(map(ord, full_name)) % 100
    values: dict[str, Any] = {
        "full_name": full_name,
        "emails": [f"{first}@example.com"],
        "phones": [f"(512) 555-01{suffix:02d}"],
        "linkedin_url": None,
        "current_title": "Senior Software Engineer",
        "summary": "Backend engineer who builds reliable APIs.",
        "location": ParsedLocation(city="Austin", state="TX", country="US"),
        "work_authorization": None,
        "work_authorization_statement": None,
        "stated_years_experience": None,
        "skills": ["Python", "PostgreSQL"],
        "work_history": [
            ParsedJob(
                title="Senior Software Engineer",
                company="Northwind Labs",
                location=None,
                start_date="2021-03",
                end_date=None,
                is_current=True,
            ),
            ParsedJob(
                title="Software Engineer",
                company="Contoso Systems",
                location=None,
                start_date="2018-01",
                end_date="2021-02",
                is_current=False,
            ),
        ],
        "education": [
            ParsedEducation(
                institution="University of Texas at Austin",
                degree="B.S.",
                field_of_study="Computer Science",
                end_year=2017,
            )
        ],
        "certifications": [],
    }
    values.update(overrides)
    return ParsedResume(**values)


def resume_text(parsed: ParsedResume, *, extra: str = "") -> str:
    """Resume text that contains every value of `parsed`, so grounding keeps them all."""
    lines = [parsed.full_name or "", parsed.current_title or "", *parsed.emails, *parsed.phones]
    if parsed.linkedin_url:
        lines.append(parsed.linkedin_url)
    loc = parsed.location
    lines.append(", ".join(p for p in (loc.city, loc.state) if p))
    if parsed.summary:
        lines += ["SUMMARY", parsed.summary]
    if parsed.work_authorization_statement:
        lines.append(parsed.work_authorization_statement)
    lines += ["SKILLS", ", ".join(parsed.skills), "EXPERIENCE"]
    for job in parsed.work_history:
        lines.append(
            f"{job.title} - {job.company} ({job.start_date} to {job.end_date or 'Present'})"
        )
    lines.append("EDUCATION")
    for entry in parsed.education:
        lines.append(
            f"{entry.degree} {entry.field_of_study}, {entry.institution}, {entry.end_year}"
        )
    for cert in parsed.certifications:
        lines.append(f"{cert.name} {cert.issuer or ''} {cert.year or ''}")
    if extra:
        lines.append(extra)
    return "\n".join(lines)


def docx_bytes(text: str) -> bytes:
    document = Document()
    for line in text.split("\n"):
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def pdf_bytes(text: str) -> bytes:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    y = 740
    for line in text.split("\n"):
        pdf.drawString(50, y, line)
        y -= 14
    pdf.save()
    return buffer.getvalue()


def answer_by_name(llm: FakeLLM, *people: ParsedResume) -> None:
    """The fake LLM returns whichever person's name appears in the resume text."""

    def handler(text: str) -> ParsedResume:
        for person in people:
            if person.full_name and person.full_name in text:
                return person
        raise AssertionError("no fake parse for this resume text")

    llm.handler = handler


def upload(
    client: TestClient,
    account: Account,
    *files: tuple[str, bytes],
    import_id: str | None = None,
) -> Any:
    payload = [
        ("files", (name, data, DOCX if name.endswith(".docx") else "application/pdf"))
        for name, data in files
    ]
    return client.post(
        f"{API}/candidate-imports/resumes",
        files=payload,
        data={"import_id": import_id} if import_id else None,
        headers=account.headers,
    )


def upload_people(
    client: TestClient, account: Account, llm: FakeLLM, *people: ParsedResume
) -> dict[str, Any]:
    """Upload one DOCX per person and return the response body (tasks run inline)."""
    answer_by_name(llm, *people)
    files = [(f"{p.full_name}.docx", docx_bytes(resume_text(p))) for p in people]
    response = upload(client, account, *files)
    assert response.status_code == 201, response.text
    return response.json()


def list_candidates(client: TestClient, account: Account, **params: Any) -> dict[str, Any]:
    response = client.get(f"{API}/candidates", params=params, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def upload_csv(client: TestClient, account: Account, content: str, name: str = "export.csv") -> Any:
    return client.post(
        f"{API}/candidate-imports/csv",
        files=[("file", (name, content.encode(), "text/csv"))],
        headers=account.headers,
    )
