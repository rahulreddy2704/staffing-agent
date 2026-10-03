"""Builders for submittal tests: a client with a contact, its job order, a candidate whose
resume carries contact details, and wrappers around the submittal endpoints."""

from typing import Any

from fastapi.testclient import TestClient

from app.ai.llm import LLMNotConfiguredError
from app.modules.submittals.writeup import FitSentence, WriteupOutput
from tests.fakes import FakeLLM
from tests.modules.matching.helpers import active_job, add_candidate
from tests.modules.preparation.helpers import RESUME, SKILLS, WORK_HISTORY
from tests.support import API, Account

CONTACT_EMAIL = "ravi.kumar.dev@gmail.com"
CONTACT_PHONE = "(469) 555-0142"
LINKEDIN = "linkedin.com/in/ravikumar-dev"
# The BS4 resume, with the candidate's contact details where resumes put them.
RESUME_WITH_CONTACTS = RESUME.replace(
    "Dallas, TX\n",
    f"Dallas, TX\n{CONTACT_EMAIL} | {CONTACT_PHONE} | {LINKEDIN}\n",
    1,
).replace(
    "• Built REST APIs with Spring Boot and PostgreSQL.\n",
    "• Built REST APIs with Spring Boot and PostgreSQL.\n"
    f"• Reach me at {CONTACT_EMAIL} or {CONTACT_PHONE}.\n",
    1,
)


def client_company(
    client: TestClient, account: Account, name: str = "Contoso Health", **contact: str
) -> dict[str, Any]:
    contacts = [{"name": "Priya Shah", "email": "priya@contoso.example", "title": "HR"} | contact]
    response = client.post(
        f"{API}/clients", json={"name": name, "contacts": contacts}, headers=account.headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def client_job(
    client: TestClient, account: Account, client_id: str, **overrides: Any
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "client_id": client_id,
        "must_have_skills": ["Java", "Spring Boot", "Kafka"],
        "nice_to_have_skills": ["Terraform"],
        "description_raw": "Java developer for a payments platform. Java, Spring Boot, Kafka.",
    }
    return active_job(client, account, **(body | overrides))


def candidate(account: Account, **overrides: Any) -> str:
    options: dict[str, Any] = {
        "title": "Java Developer",
        "skills": SKILLS,
        "years": 8,
        "work_authorization": "h1b",
        "resume_text": RESUME_WITH_CONTACTS,
        "work_history": WORK_HISTORY,
    }
    return add_candidate(account, "Ravi Kumar", **(options | overrides))


def make(
    client: TestClient, account: Account, job_id: str, candidate_id: str, expect: int = 201, **body
) -> dict[str, Any]:
    response = client.post(
        f"{API}/jobs/{job_id}/candidates/{candidate_id}/submittal",
        json=body,
        headers=account.headers,
    )
    assert response.status_code == expect, response.text
    return response.json()


def call(
    client: TestClient, account: Account, method: str, path: str, expect: int = 200, **body
) -> dict[str, Any]:
    response = client.request(
        method, f"{API}/submittals{path}", json=body or None, headers=account.headers
    )
    assert response.status_code == expect, response.text
    return response.json()


def fit_answer(llm: FakeLLM, *sentences: tuple[str, list[str]]) -> None:
    """The fake model writes these fit lines; other calls (matching) get no answer."""
    output = WriteupOutput(fit=[FitSentence(text=t, source_ids=ids) for t, ids in sentences])

    def handler(text: str) -> Any:
        if "<resume>" in text and "Total years of experience" in text:
            return output
        return LLMNotConfiguredError("not this call")

    llm.handler = handler
