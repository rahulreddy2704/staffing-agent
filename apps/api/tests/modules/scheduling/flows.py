"""Shared steps for the lifecycle tests: a booked interview, and calls on it."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from tests.modules.outreach.helpers import Outbox
from tests.modules.scheduling.helpers import (
    Sent,
    candidate_phone,
    create_offer,
    interviews,
    link_token,
    page,
    pick,
    sent_submittal,
)
from tests.support import API, Account


@dataclass
class Booked:
    sent: Sent
    phone: str
    token: str
    offer: dict[str, Any]
    interview_id: str
    slot_ids: list[str]


def book_first(
    client: TestClient,
    owner: Account,
    sms: Outbox,
    admin_engine: Engine,
    moments: list[datetime],
    *,
    which: int = 0,
    **options: Any,
) -> Booked:
    """A sent submittal, an offer of `moments`, and the candidate booking time number `which`
    from the text."""
    submitted = sent_submittal(client, owner, **options)
    return book_for(client, owner, sms, admin_engine, submitted, moments, which=which)


def book_for(
    client: TestClient,
    owner: Account,
    sms: Outbox,
    admin_engine: Engine,
    submitted: Sent,
    moments: list[datetime],
    *,
    which: int = 0,
    **offer: Any,
) -> Booked:
    phone = candidate_phone(admin_engine, submitted.candidate_id)
    made = create_offer(client, owner, submitted.submission_id, moments, **offer)
    token = link_token(sms, phone)
    chosen = page(client, token)["slots"][which]
    pick(client, token, "book", slot_id=chosen["id"])
    (interview,) = [
        i
        for i in interviews(admin_engine, owner.agency_id)
        if str(i["submission_id"]) == submitted.submission_id and i["status"] == "scheduled"
    ]
    return Booked(
        submitted,
        phone,
        token,
        made,
        str(interview["id"]),
        [slot["id"] for slot in made["slots"]],
    )


def recruiter_call(
    client: TestClient,
    owner: Account,
    interview_id: str,
    action: str,
    expect: int = 200,
    **body: Any,
) -> dict[str, Any]:
    response = client.post(
        f"{API}/interviews/{interview_id}/{action}", json=body, headers=owner.headers
    )
    assert response.status_code == expect, response.text
    return response.json()


def interview_row(admin_engine: Engine, agency_id: str, interview_id: str) -> dict[str, Any]:
    (row,) = [i for i in interviews(admin_engine, agency_id) if str(i["id"]) == interview_id]
    return row
