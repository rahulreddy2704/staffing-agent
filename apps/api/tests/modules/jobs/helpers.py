"""Builders for job order tests: parse results, job texts that contain them, inbound emails."""

from typing import Any

from fastapi.testclient import TestClient

from app.modules.jobs.parsing import JobLocation, JobRates, ParsedJobOrder
from tests.fakes import FakeLLM
from tests.support import API, Account

WEBHOOK_SECRET = "test-webhook-secret-0123456789abcdef"


def parsed_job(title: str = "Senior Java Developer", **overrides: Any) -> ParsedJobOrder:
    values: dict[str, Any] = {
        "title": title,
        "client_name": "Contoso Health",
        "must_have_skills": ["Java", "Spring Boot", "PostgreSQL"],
        "nice_to_have_skills": ["Kafka"],
        "min_years_experience": 7,
        "location": JobLocation(city="Dallas", state="TX", country="US"),
        "remote_type": "hybrid",
        "employment_type": "contract",
        "duration": "6 months, likely extension",
        "start_date": None,
        "openings": 2,
        "rates": JobRates(bill_rate=95, pay_rate_min=None, pay_rate_max=70, rate_unit="hour"),
        "work_authorization_allowed": ["us_citizen", "green_card"],
        "work_authorization_statement": "USC/GC only",
        "c2c_allowed": False,
        "interview_process": "Phone screen, then a video panel",
    }
    values.update(overrides)
    return ParsedJobOrder(**values)


def job_text(job: ParsedJobOrder) -> str:
    """Job order text containing every value of `job`, so grounding keeps them all."""
    lines = [
        f"{job.title} - {job.client_name or 'Confidential client'}",
        f"Location: {job.location.city}, {job.location.state} ({job.remote_type})",
        f"Duration: {job.duration}",
        f"Positions: {job.openings}",
        f"Bill rate: ${job.rates.bill_rate}/hr  Max pay: ${job.rates.pay_rate_max}/hr W2",
        f"Work authorization: {job.work_authorization_statement}. No C2C.",
        f"Required: {job.min_years_experience}+ years; " + ", ".join(job.must_have_skills),
        "Nice to have: " + ", ".join(job.nice_to_have_skills),
        f"Interview: {job.interview_process}",
    ]
    return "\n".join(lines)


def answer_with(llm: FakeLLM, *jobs: ParsedJobOrder) -> None:
    """The fake LLM returns whichever job's title appears in the text."""

    def handler(text: str) -> ParsedJobOrder:
        for job in jobs:
            if job.title and job.title in text:
                return job
        raise AssertionError("no fake parse for this job text")

    llm.handler = handler


def paste(client: TestClient, account: Account, text: str, **extra: Any) -> dict[str, Any]:
    response = client.post(
        f"{API}/jobs/intake/paste", json={"text": text, **extra}, headers=account.headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def get_job(client: TestClient, account: Account, job_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/jobs/{job_id}", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def intake_address(client: TestClient, account: Account) -> str:
    return client.get(f"{API}/intake-address", headers=account.headers).json()["address"]


def email_fields(to: str, text: str, **overrides: str) -> dict[str, str]:
    fields = {
        "from": "Sam Recruiter <sam@northstar.example>",
        "to": to,
        "subject": "Fwd: Req 4471 - Senior Java Developer",
        "text": text,
        "html": "",
        "headers": (
            "Message-ID: <req-4471@mail.example>\n"
            "Date: Mon, 21 Sep 2026 09:14:00 -0500\n"
            "From: Sam Recruiter <sam@northstar.example>\n"
            f"To: {to}\n"
        ),
        "envelope": f'{{"to":["{to}"],"from":"sam@northstar.example"}}',
        "SPF": "pass",
        "dkim": "{@northstar.example : pass}",
        "attachments": "0",
        "attachment-info": "{}",
    }
    fields.update(overrides)
    return fields


def post_email(
    client: TestClient,
    fields: dict[str, str],
    files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
    secret: str = WEBHOOK_SECRET,
) -> Any:
    return client.post(f"{API}/inbound/email/{secret}", data=fields, files=files or None)
