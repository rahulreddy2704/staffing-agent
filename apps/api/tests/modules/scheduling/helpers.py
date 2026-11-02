"""Builders for scheduling tests: a candidate whose submittal went to the client, offers of the
client's times, the public page calls, and a fake calendar provider that records its events."""

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.modules.scheduling.providers.base import (
    BusyRange,
    CalendarError,
    EventSpec,
    ProviderEvent,
)
from tests.modules.matching.helpers import add_candidate
from tests.modules.outreach.helpers import Clock, Outbox, ready
from tests.modules.preparation.helpers import SKILLS, WORK_HISTORY
from tests.modules.submittals.helpers import (
    RESUME_WITH_CONTACTS,
    call,
    client_company,
    client_job,
    make,
)
from tests.support import API, Account


@dataclass
class FakeCalendar:
    """A calendar provider that records what it is asked, like a recruiter's calendar would."""

    name: str = "fake"
    events: dict[str, EventSpec] = field(default_factory=dict)
    calls: list[tuple[str, str, EventSpec]] = field(default_factory=list)
    failure: CalendarError | None = None

    def _check(self) -> None:
        if self.failure is not None:
            raise self.failure

    def create_event(self, spec: EventSpec) -> ProviderEvent:
        self._check()
        external_id = f"evt-{len(self.events) + 1}"
        self.events[external_id] = spec
        self.calls.append(("create", external_id, spec))
        return ProviderEvent(external_id, tuple(who.email for who in spec.attendees))

    def update_event(self, external_id: str, spec: EventSpec) -> ProviderEvent:
        self._check()
        self.events[external_id] = spec
        self.calls.append(("update", external_id, spec))
        return ProviderEvent(external_id, tuple(who.email for who in spec.attendees))

    def cancel_event(self, external_id: str, spec: EventSpec) -> ProviderEvent:
        self._check()
        self.events.pop(external_id, None)
        self.calls.append(("cancel", external_id, spec))
        return ProviderEvent(external_id, tuple(who.email for who in spec.attendees))

    def free_busy(self, start: datetime, end: datetime) -> list[BusyRange]:
        return []

    def kinds(self) -> list[str]:
        return [kind for kind, _, _ in self.calls]


@dataclass
class Sent:
    """A candidate whose submittal went to the client, and what the tests need to know."""

    submission_id: str
    job_id: str
    candidate_id: str
    client_email: str


def sent_submittal(
    client: TestClient,
    owner: Account,
    *,
    name: str = "Ravi Kumar",
    job: dict[str, Any] | None = None,
    candidate_id: str | None = None,
    sms_number: str | None = None,
    **candidate_options: Any,
) -> Sent:
    """An active client job, a candidate who agreed to texts, and their submittal approved and
    sent (downloaded for the client's portal), so an interview can be scheduled. Pass `job` to
    submit another candidate to the same job, or `candidate_id` to submit the same candidate to
    another client."""
    ready(client, owner, **({"sms_number": sms_number} if sms_number else {}))
    if job is None:
        company = client_company(client, owner, name=f"Client of {name} {uuid.uuid4().hex[:6]}")
        job = client_job(client, owner, company["id"])
    if candidate_id is None:
        options: dict[str, Any] = {
            "title": "Java Developer",
            "skills": SKILLS,
            "years": 8,
            "work_authorization": "h1b",
            "resume_text": RESUME_WITH_CONTACTS,
            "work_history": WORK_HISTORY,
            "sms_opt_in": True,
        }
        candidate_id = add_candidate(owner, name, **(options | candidate_options))
    pack = make(client, owner, job["id"], candidate_id, rate_submitted="95")
    call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        delivery="download",
        version=pack["version"],
    )
    return Sent(
        submission_id=pack["id"],
        job_id=job["id"],
        candidate_id=candidate_id,
        client_email="priya@contoso.example",
    )


def at(clock: Clock, days: int, hour: int = 16, minute: int = 0) -> datetime:
    """A moment `days` after the test clock's day, at `hour` UTC (10-11 am in Texas)."""
    return clock.now.replace(hour=hour, minute=minute) + timedelta(days=days)


def slot_bodies(*moments: datetime) -> list[dict[str, str]]:
    return [{"starts_at": moment.isoformat()} for moment in moments]


def offer_body(submission_id: str, moments: list[datetime], **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "submission_id": submission_id,
        "slots": slot_bodies(*moments),
        "timezone": "America/Chicago",
        "duration_minutes": 30,
        "interview_type": "video",
        "meeting_link": "https://meet.example.com/abc",
    }
    return body | overrides


def create_offer(
    client: TestClient,
    owner: Account,
    submission_id: str,
    moments: list[datetime],
    expect: int = 201,
    **overrides: Any,
) -> dict[str, Any]:
    response = client.post(
        f"{API}/interview-offers",
        json=offer_body(submission_id, moments, **overrides),
        headers=owner.headers,
    )
    assert response.status_code == expect, response.text
    return response.json()


def token_in(body: str) -> str:
    found = re.search(r"/i/([0-9a-f]{32})", body)
    assert found, body
    return found.group(1)


def link_token(sent: Outbox, phone: str) -> str:
    return token_in(sent.sms_to(phone)[-1].body)


def candidate_phone(admin_engine: Engine, candidate_id: str) -> str:
    return rows(
        admin_engine, "SELECT phones[1] AS p FROM candidates WHERE id = :id", id=candidate_id
    )[0]["p"]


def rows(admin_engine: Engine, sql: str, **params: Any) -> list[dict[str, Any]]:
    with admin_engine.begin() as conn:
        return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def page(client: TestClient, token: str, expect: int = 200) -> dict[str, Any]:
    response = client.get(f"{API}/schedule/{token}")
    assert response.status_code == expect, response.text
    return response.json()


def pick(
    client: TestClient, token: str, action: str, expect: int = 200, **body: Any
) -> dict[str, Any]:
    response = client.post(f"{API}/schedule/{token}/{action}", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def interviews(admin_engine: Engine, agency_id: str) -> list[dict[str, Any]]:
    return rows(
        admin_engine,
        "SELECT * FROM interviews WHERE agency_id = :a ORDER BY created_at",
        a=agency_id,
    )


def notices(admin_engine: Engine, agency_id: str) -> list[dict[str, Any]]:
    return rows(
        admin_engine,
        "SELECT * FROM interview_notices WHERE agency_id = :a ORDER BY created_at, kind, audience",
        a=agency_id,
    )


TEXAS = ZoneInfo("America/Chicago")


def texas_at(clock: Clock, days: int, hour: int, minute: int = 0) -> datetime:
    """A moment `days` after the test clock's day at `hour`:`minute` Texas time. The UTC offset
    follows daylight saving, so the local hour stays right on both sides of the change."""
    day = (clock.now + timedelta(days=days)).date()
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TEXAS).astimezone(UTC)


def clock_text(moment: datetime) -> str:
    """The time as the app writes it in Texas, e.g. '10:00 AM CST' or '11:00 AM CDT'."""
    local = moment.astimezone(TEXAS)
    return f"{local.hour % 12 or 12}:{local:%M} {local:%p} {local:%Z}"
