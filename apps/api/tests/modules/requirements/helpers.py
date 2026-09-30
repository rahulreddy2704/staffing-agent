"""Builders for requirement tests: vendor postings, paste and feed calls."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.support import API, Account

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "requirements"

JD = """Responsibilities:
- Design, develop and maintain {skill} services for payment processing
- Build event-driven integrations using Apache Kafka and REST APIs
- Write unit and integration tests, and take part in code reviews
- Deploy to OpenShift with Jenkins pipelines and support production releases
Required: 8+ years of {skill}, Oracle, MongoDB, Docker, Kubernetes, banking domain."""


def posting(
    title: str = "Senior Java Developer",
    *,
    terms: str = "Tax Terms: C2C",
    visa: str = "",
    location: str = "Charlotte, NC (Hybrid)",
    client: str = "Harrowgate Financial Services",
    skill: str = "Java Spring Boot",
    vendor: str = "Rivulet Tech Solutions",
    contact: str = "srikanth@rivulettech.example",
) -> str:
    lines = [
        f"Subject: {title} - {location} - C2C" if "C2C" in terms else f"Subject: {title}",
        "",
        "Hi Partner,",
        f"Job Title: {title}",
        f"Location: {location}",
        f"End Client: {client}",
        terms,
        visa,
        JD.format(skill=skill),
        f"Please share resumes to {contact}",
        "",
        "Thanks & Regards,",
        "Srikanth Bollu",
        vendor,
    ]
    return "\n".join(line for line in lines if line is not None)


def fixture(name: str) -> str:
    path = FIXTURES / name if (FIXTURES / name).exists() else FIXTURES / "dedupe" / name
    return path.read_text(encoding="utf-8")


def paste(client: TestClient, account: Account, text: str, **extra: Any) -> dict[str, Any]:
    response = client.post(
        f"{API}/requirements/intake/paste", json={"text": text, **extra}, headers=account.headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def feed(client: TestClient, account: Account, **params: Any) -> dict[str, Any]:
    response = client.get(f"{API}/requirements", params=params, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def feed_ids(client: TestClient, account: Account, **params: Any) -> set[str]:
    """Every requirement id in the feed (all members of all groups)."""
    body = feed(client, account, **params)
    return {item["id"] for group in body["groups"] for item in group["items"]}


def get(client: TestClient, account: Account, job_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/requirements/{job_id}", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()
