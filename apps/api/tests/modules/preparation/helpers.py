"""Builders for preparation tests: a consultant with a real-looking resume, a job, and small
wrappers around the prepare & verify endpoints."""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import Candidate, RateUnit, TaxTerm
from app.modules.preparation.tailoring import TailorOutput
from tests.fakes import FakeLLM
from tests.modules.matching.helpers import active_job, add_candidate
from tests.support import API, Account

RESUME = """Ravi Kumar
Java Developer
Dallas, TX
PROFESSIONAL SUMMARY
• 8 years of experience building Java services for banking clients.
• Built REST APIs with Spring Boot and PostgreSQL.
TECHNICAL SKILLS
Java, Spring Boot, PostgreSQL, Kafka, Docker, Jenkins
PROFESSIONAL EXPERIENCE
Client: First Harbor Bank, Charlotte, NC Jan 2021 – Present
Role: Java Developer
Responsibilities:
• Developed payment microservices in Java and Spring Boot handling 2 million transactions a day.
• Wrote unit tests with JUnit and Mockito for the payments team.
• Streamed account events to Kafka topics for downstream reporting.
Environment: Java 11, Spring Boot, Kafka, PostgreSQL, Docker
Northwind Software, Austin, TX Jun 2017 – Dec 2020
Software Engineer
• Maintained internal billing tools written in Java.
• Automated builds and deployments with Jenkins pipelines.
EDUCATION
B.S. in Computer Science, University of Texas, 2017
"""

WORK_HISTORY = [
    {
        "title": "Java Developer",
        "company": "First Harbor Bank",
        "location": "Charlotte, NC",
        "start_date": "2021-01",
        "end_date": None,
        "is_current": True,
    },
    {
        "title": "Software Engineer",
        "company": "Northwind Software",
        "location": "Austin, TX",
        "start_date": "2017-06",
        "end_date": "2020-12",
        "is_current": False,
    },
]
SKILLS = ["Java", "Spring Boot", "PostgreSQL", "Kafka", "Docker", "Jenkins"]


def add_consultant(account: Account, **overrides: Any) -> str:
    """A bench consultant (H1B, C2C, $60-70/hr, Dallas) with RESUME parsed; returns the id."""
    options: dict[str, Any] = {
        "title": "Java Developer",
        "skills": SKILLS,
        "years": 8,
        "work_authorization": "h1b",
        "resume_text": RESUME,
        "work_history": WORK_HISTORY,
    }
    bench = {
        "tax_terms_ok": [TaxTerm.C2C.value],
        "target_rate_min": 60,
        "target_rate_max": 70,
    }
    for key in list(overrides):
        if key in bench:
            bench[key] = overrides.pop(key)
    candidate_id = add_candidate(account, "Ravi Kumar", **(options | overrides))
    with tenant_session(uuid.UUID(account.agency_id)) as db:
        candidate = db.get(Candidate, uuid.UUID(candidate_id))
        assert candidate is not None
        candidate.target_rate_unit = RateUnit.HOUR if bench["target_rate_min"] is not None else None
        for key, value in bench.items():
            setattr(candidate, key, value)
        log_activity(
            db,
            actor=Actor.system(),
            action="candidate.updated",
            entity_type="candidate",
            entity_id=candidate.id,
            metadata={"via": "test"},
        )
        db.commit()
    return candidate_id


def java_requirement(client: TestClient, account: Account, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "must_have_skills": ["Java", "Spring Boot", "Kafka"],
        "nice_to_have_skills": ["Docker"],
        "remote_type": "remote",
        "pay_rate_max": 70,
        "c2c_allowed": True,
        "description_raw": "Java developer for a payments platform. Java, Spring Boot, Kafka.",
    }
    return active_job(client, account, **(body | overrides))


def pair(job_id: str, candidate_id: str) -> str:
    return f"{API}/jobs/{job_id}/candidates/{candidate_id}"


def open_panel(client: TestClient, account: Account, job_id: str, candidate_id: str) -> dict:
    response = client.post(f"{pair(job_id, candidate_id)}/preparation", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def get_panel(client: TestClient, account: Account, job_id: str, candidate_id: str) -> dict:
    response = client.get(f"{pair(job_id, candidate_id)}/preparation", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def confirm_rtr(client: TestClient, account: Account, job_id: str, candidate_id: str) -> dict:
    response = client.put(
        f"{pair(job_id, candidate_id)}/rtr",
        json={"method": "email", "note": "Consultant replied yes"},
        headers=account.headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def check(panel_or_verification: dict, name: str) -> dict:
    verification = panel_or_verification.get("verification") or panel_or_verification
    return next(item for item in verification["checks"] if item["name"] == name)


def answer(llm: FakeLLM, output: TailorOutput | Exception) -> None:
    llm.handler = lambda text: output


def tailor_calls(llm: FakeLLM) -> list[dict[str, Any]]:
    """The fake LLM's tailoring calls (matching's rerank calls it too)."""
    return [call for call in llm.calls if call["schema"] is TailorOutput]
