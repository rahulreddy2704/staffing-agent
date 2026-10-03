"""Builders for outreach tests: an agency ready to text and email, a job with matches, and
posts to the Twilio webhook."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.modules.integrations.email_sender import EmailMessage
from app.modules.integrations.sms_sender import SmsMessage
from tests.modules.matching.helpers import active_job, add_candidate
from tests.support import API, Account

SMS_SECRET = "test-sms-secret-0123456789abcdef0123"
AGENCY_NUMBER = "+15125550100"
POSTAL = "100 Congress Ave, Austin, TX 78701"
JAVA = ["Java", "Spring Boot", "PostgreSQL"]


@dataclass
class Clock:
    now: datetime


@dataclass
class Outbox:
    sms: list[SmsMessage] = field(default_factory=list)
    email: list[EmailMessage] = field(default_factory=list)
    sms_error: Exception | None = None

    def sms_to(self, number: str) -> list[SmsMessage]:
        return [m for m in self.sms if m.to == number]


def ready(client: TestClient, account: Account, **overrides: Any) -> dict[str, Any]:
    body = {"sms_number": AGENCY_NUMBER, "postal_address": POSTAL} | overrides
    response = client.patch(f"{API}/outreach/settings", json=body, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def candidates(account: Account, count: int, **options: Any) -> list[str]:
    options = {"skills": JAVA, "sms_opt_in": True} | options
    return [add_candidate(account, f"Casey{i} Tester", **options) for i in range(count)]


def matched_job(client: TestClient, account: Account, **overrides: Any) -> dict[str, Any]:
    """An active job (matching runs on activation, inline in tests)."""
    return active_job(client, account, **overrides)


def contact(
    client: TestClient, account: Account, job_id: str, expect: int = 200, **body: Any
) -> dict[str, Any]:
    response = client.post(f"{API}/jobs/{job_id}/outreach", json=body, headers=account.headers)
    assert response.status_code == expect, response.text
    return response.json()


def text_in(
    client: TestClient, from_number: str, body: str, *, sid: str, to: str = AGENCY_NUMBER
) -> Any:
    fields = {"MessageSid": sid, "From": from_number, "To": to, "Body": body, "NumMedia": "0"}
    return client.post(f"{API}/inbound/sms/{SMS_SECRET}", data=fields)


def phone_of(admin_engine: Engine, candidate_id: str) -> str:
    return rows(
        admin_engine, "SELECT phones[1] AS p FROM candidates WHERE id = :id", id=candidate_id
    )[0]["p"]


def rows(admin_engine: Engine, sql: str, **params: Any) -> list[dict[str, Any]]:
    with admin_engine.begin() as conn:
        return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def messages(admin_engine: Engine, agency_id: str) -> list[dict[str, Any]]:
    return rows(
        admin_engine,
        "SELECT * FROM outreach_messages WHERE agency_id = :a ORDER BY created_at",
        a=agency_id,
    )
