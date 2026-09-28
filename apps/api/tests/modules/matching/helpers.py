"""Builders for matching tests: candidates written straight to the database (with a parsed
resume when resume text is given), active jobs made through the API, and fake AI rankings."""

import itertools
import re
import uuid
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates import embedding, normalize
from app.modules.candidates.models import (
    Candidate,
    CandidateResume,
    CandidateSource,
    CandidateStatus,
    RateUnit,
    ResumeStatus,
    WorkAuthorization,
)
from app.modules.matching.rerank import CandidateAssessment, RerankOutput
from tests.fakes import FakeLLM
from tests.support import API, Account

_phones = itertools.count(1000)


def add_candidate(
    account: Account,
    full_name: str,
    *,
    title: str | None = "Software Engineer",
    skills: list[str] | None = None,
    years: float | None = 5,
    city: str | None = "Dallas",
    state: str | None = "TX",
    work_authorization: str | None = None,
    rate: float | None = None,
    rate_unit: str | None = None,
    status: str = "active",
    email_opt_out: bool = False,
    sms_opt_in: bool = False,
    summary: str | None = None,
    resume_text: str | None = None,
    work_history: list[dict[str, Any]] | None = None,
    embed: bool = False,
) -> str:
    """Add one candidate (and a parsed resume when `resume_text` is given); returns the id."""
    agency_id = uuid.UUID(account.agency_id)
    number = next(_phones)
    first = re.sub(r"[^a-z]", "", full_name.split()[0].lower())
    candidate = Candidate(
        id=uuid.uuid4(),
        full_name=full_name,
        name_key=normalize.name_key(full_name),
        emails=[f"{first}.{number}@example.com"],
        phones=[f"+1512555{number:04d}"],
        title=title,
        summary=summary,
        city=city,
        state=state,
        country="US",
        work_authorization=WorkAuthorization(work_authorization) if work_authorization else None,
        skills=skills if skills is not None else ["Python"],
        years_experience=Decimal(str(years)) if years is not None else None,
        rate_expectation=Decimal(str(rate)) if rate is not None else None,
        rate_unit=RateUnit(rate_unit) if rate_unit else None,
        source=CandidateSource.CSV_IMPORT,
        status=CandidateStatus(status),
        email_opt_out=email_opt_out,
        sms_opt_in=sms_opt_in,
    )
    with tenant_session(agency_id) as db:
        db.add(candidate)
        if resume_text is not None or work_history is not None:
            db.add(
                CandidateResume(
                    id=uuid.uuid4(),
                    candidate=candidate,
                    version=1,
                    filename="resume.txt",
                    content_type="text/plain",
                    file_size=len(resume_text or ""),
                    file_key=f"test/{uuid.uuid4().hex}",
                    file_sha256=uuid.uuid4().hex * 2,
                    status=ResumeStatus.PARSED,
                    raw_text=resume_text or "",
                    parsed_json={
                        "work_history": work_history or [],
                        "education": [],
                        "certifications": [],
                    },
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
    if embed:
        embedding.embed_candidates(agency_id, [candidate.id])
    return str(candidate.id)


def java_job(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": "Senior Java Developer",
        "must_have_skills": ["Java", "Spring Boot", "PostgreSQL"],
        "nice_to_have_skills": ["Kafka"],
        "min_years_experience": 5,
        "city": "Dallas",
        "state": "TX",
        "remote_type": "hybrid",
        "employment_type": "contract",
        "pay_rate_max": 70,
        "rate_unit": "hour",
    }
    return body | overrides


def create_job(client: TestClient, account: Account, **overrides: Any) -> dict[str, Any]:
    response = client.post(f"{API}/jobs", json=java_job(**overrides), headers=account.headers)
    assert response.status_code == 201, response.text
    return response.json()


def activate(client: TestClient, account: Account, job_id: str) -> dict[str, Any]:
    response = client.post(f"{API}/jobs/{job_id}/activate", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def active_job(client: TestClient, account: Account, **overrides: Any) -> dict[str, Any]:
    job = create_job(client, account, **overrides)
    return activate(client, account, job["id"])


def matches(client: TestClient, account: Account, job_id: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"{API}/jobs/{job_id}/matches", params=params, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def rerun(client: TestClient, account: Account, job_id: str) -> dict[str, Any]:
    response = client.post(f"{API}/jobs/{job_id}/matches/run", headers=account.headers)
    assert response.status_code == 202, response.text
    return response.json()


def ranked_ids(listing: dict[str, Any]) -> list[str]:
    return [item["candidate"]["id"] for item in listing["items"]]


_KEY = re.compile(r'<candidate key="(c\d+)">(.*?)</candidate>', re.S)


def ai_scores(llm: FakeLLM, score_of: Any) -> None:
    """The fake AI scores each candidate profile with `score_of(profile_text) -> int`."""

    def handler(text: str) -> RerankOutput:
        return RerankOutput(
            assessments=[
                CandidateAssessment(
                    key=key,
                    score=score_of(body),
                    summary=f"Assessed {key}",
                    strengths=["Relevant experience"],
                    gaps=[],
                )
                for key, body in _KEY.findall(text)
            ]
        )

    llm.handler = handler
