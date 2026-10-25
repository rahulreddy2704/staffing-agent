"""Builders for submission tests: bench consultants with a stored resume, requirements pasted
through BS2's intake, and the apply calls."""

import itertools
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates import normalize
from app.modules.candidates.models import (
    BenchStatus,
    Candidate,
    CandidateResume,
    CandidateSource,
    CandidateStatus,
    ResumeStatus,
    WorkAuthorization,
)
from app.modules.integrations.errors import IntegrationError
from app.modules.integrations.file_storage import get_file_storage
from app.modules.integrations.smtp_sender import OutgoingEmail, SmtpConfig
from tests.modules.requirements.helpers import paste, posting
from tests.support import API, Account, execute_as_owner

RESUME_BYTES = b"%PDF-1.4\n% Ravi's resume\n"
_numbers = itertools.count(2000)


class FakeSmtp:
    """Stands in for the SMTP transport. `failures` are raised by the next calls, in order."""

    def __init__(self) -> None:
        self.verified: list[SmtpConfig] = []
        self.sent: list[tuple[SmtpConfig, OutgoingEmail]] = []
        self.failures: list[IntegrationError] = []

    def _maybe_fail(self) -> None:
        if self.failures:
            raise self.failures.pop(0)

    def verify(self, config: SmtpConfig) -> None:
        self._maybe_fail()
        self.verified.append(config)

    def send(self, config: SmtpConfig, email: OutgoingEmail) -> None:
        self._maybe_fail()
        self.sent.append((config, email))


def bench_consultant(
    account: Account,
    full_name: str = "Ravi Kumar",
    *,
    work_authorization: str | None = "h1b",
    skills: list[str] | None = None,
    resume: bool = True,
    bench_status: BenchStatus | None = BenchStatus.ON_BENCH,
    status: str = "active",
) -> str:
    """A consultant on the bench, with a parsed resume whose file is in storage."""
    agency_id = uuid.UUID(account.agency_id)
    number = next(_numbers)
    candidate = Candidate(
        id=uuid.uuid4(),
        full_name=full_name,
        name_key=normalize.name_key(full_name),
        emails=[f"consultant.{number}@example.com"],
        phones=[f"+1214555{number:04d}"],
        title="Java Developer",
        city="Dallas",
        state="TX",
        country="US",
        work_authorization=WorkAuthorization(work_authorization) if work_authorization else None,
        skills=skills if skills is not None else ["Java", "Spring Boot", "Kafka", "AWS"],
        years_experience=Decimal("8"),
        availability="Immediately",
        source=CandidateSource.RESUME_UPLOAD,
        status=CandidateStatus(status),
        is_bench=bench_status is not None,
        bench_status=bench_status,
        bench_since=datetime.now(UTC).date() if bench_status is not None else None,
        tax_terms_ok=["c2c"],
    )
    with tenant_session(agency_id) as db:
        db.add(candidate)
        if resume:
            key = f"test/{uuid.uuid4().hex}"
            get_file_storage().put(key, RESUME_BYTES, "application/pdf")
            db.add(
                CandidateResume(
                    id=uuid.uuid4(),
                    candidate=candidate,
                    version=1,
                    filename="Ravi Kumar - Resume.pdf",
                    content_type="application/pdf",
                    file_size=len(RESUME_BYTES),
                    file_key=key,
                    file_sha256=uuid.uuid4().hex * 2,
                    status=ResumeStatus.PARSED,
                    raw_text="Java developer",
                    parsed_json={"work_history": [], "education": [], "certifications": []},
                )
            )
        log_activity(
            db,
            actor=Actor.system(),
            action="candidate.created",
            entity_type="candidate",
            entity_id=candidate.id,
            metadata={"via": "test"},
        )
        db.commit()
    return str(candidate.id)


def requirement(
    client: TestClient,
    account: Account,
    *,
    end_client: str = "Harrowgate Financial Services",
    vendor: str = "Rivulet Tech Solutions",
    contact: str = "srikanth@rivulettech.example",
    title: str = "Senior Java Developer",
    location: str = "Charlotte, NC (Hybrid)",
    posting_url: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """A C2C requirement pasted through BS2's intake (apply method: email to the contact), with
    the vendor step done so Apply is unlocked. Tests of the vendor step itself use `paste`."""
    text = posting(title, client=end_client, vendor=vendor, contact=contact, location=location)
    body = {"posting_url": posting_url} if posting_url else {}
    job = paste(client, account, text, **body, **extra)
    confirm_vendor(client, account, job["id"])
    return job


def confirm_vendor(client: TestClient, account: Account, job_id: str) -> None:
    """Walk the vendor step to "confirmed open": sent, replied, confirmed."""
    base = f"{API}/requirements/{job_id}/vendor-contact"
    steps = [
        ("emailed", {"subject": "Still open?", "body": "Is the role still open?"}),
        ("replied", {"note": "Open, send candidates"}),
        ("confirm", None),
    ]
    for step, body in steps:
        response = client.post(f"{base}/{step}", json=body, headers=account.headers)
        assert response.status_code == 200, response.text


def set_job(admin_engine: Any, job_id: str, **columns: Any) -> None:
    """Change requirement columns directly (a portal posting, an expired one, a group)."""
    assignments = ", ".join(f"{name} = :{name}" for name in columns)
    execute_as_owner(
        admin_engine, f"UPDATE job_orders SET {assignments} WHERE id = :id", id=job_id, **columns
    )


def apply(client: TestClient, account: Account, job_id: str, candidate_id: str, **body: Any) -> Any:
    return client.post(
        f"{API}/jobs/{job_id}/candidates/{candidate_id}/apply", json=body, headers=account.headers
    )


def applied(
    client: TestClient, account: Account, job_id: str, candidate_id: str, **body: Any
) -> dict:
    """Apply and confirm "Applied? Yes"; returns the submission."""
    response = apply(client, account, job_id, candidate_id, **body)
    assert response.status_code == 200, response.text
    submission_id = response.json()["submission"]["id"]
    confirmed = client.post(
        f"{API}/submissions/{submission_id}/applied", json={}, headers=account.headers
    )
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def connect_mailbox(client: TestClient, account: Account, **overrides: Any) -> dict[str, Any]:
    body = {
        "from_name": "Riley Recruiter",
        "from_email": "riley@acme-staffing.example",
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 465,
        "security": "ssl",
        "username": "riley@acme-staffing.example",
        "password": "app-password-1234",
    } | overrides
    response = client.put(f"{API}/me/mailbox", json=body, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()
