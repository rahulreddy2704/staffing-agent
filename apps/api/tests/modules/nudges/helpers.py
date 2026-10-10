"""Builders for nudge tests: an agency that can text, its rules (seeded before the first
outreach, as a visit to Settings does), a contacted candidate, and the engine run at the
test's clock."""

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.jobs.models import ApplyMethod
from app.modules.nudges import engine
from app.modules.submissions.models import AppliedVia, Submission, SubmissionStatus
from tests.modules.outreach.helpers import (
    Clock,
    candidates,
    contact,
    matched_job,
    messages,
    phone_of,
    ready,
    rows,
    text_in,
)
from tests.support import API, Account, signup


@dataclass
class World:
    owner: Account
    job: dict[str, Any]
    candidate_id: str
    phone: str


def rules(client: TestClient, account: Account) -> dict[str, dict[str, Any]]:
    """The agency's rules by trigger. The first read creates them."""
    response = client.get(f"{API}/nudges/rules", headers=account.headers)
    assert response.status_code == 200, response.text
    return {rule["trigger"]: rule for rule in response.json()["items"]}


def set_rule(
    client: TestClient, account: Account, trigger: str, expect: int = 200, **fields: Any
) -> dict[str, Any]:
    rule = rules(client, account)[trigger]
    response = client.patch(
        f"{API}/nudges/rules/{rule['id']}", json=fields, headers=account.headers
    )
    assert response.status_code == expect, response.text
    return response.json()


def world(
    client: TestClient, admin_engine: Engine, *, contacted: bool = True, number: str | None = None
) -> World:
    """An agency with texting set up, its rules created, one candidate and an active job; the
    candidate is texted when `contacted` (that message is what a no-reply nudge follows)."""
    owner = signup(client)
    ready(client, owner, **({"sms_number": number} if number else {}))
    rules(client, owner)
    (candidate_id,) = candidates(owner, 1)
    job = matched_job(client, owner)
    if contacted:
        contact(client, owner, job["id"])
    return World(owner, job, candidate_id, phone_of(admin_engine, candidate_id))


def run(account: Account, clock: Clock, after: timedelta | None = None) -> Counter[str]:
    """Move the clock on, then do every rule step that is due."""
    if after is not None:
        clock.now += after
    return engine.run_agency(uuid.UUID(account.agency_id), clock.now)


def steps(admin_engine: Engine, account: Account) -> list[dict[str, Any]]:
    return rows(
        admin_engine,
        "SELECT r.trigger, s.step, s.status, s.reason, s.message_id, s.subject_id, s.candidate_id"
        " FROM nudge_steps s JOIN nudge_rules r ON r.id = s.rule_id"
        " WHERE s.agency_id = :a ORDER BY s.fired_at, s.step, r.trigger",
        a=account.agency_id,
    )


def nudge_messages(admin_engine: Engine, account: Account) -> list[dict[str, Any]]:
    """The outreach messages that nudges sent."""
    ids = {str(s["message_id"]) for s in steps(admin_engine, account) if s["message_id"]}
    return [m for m in messages(admin_engine, account.agency_id) if str(m["id"]) in ids]


def tasks(admin_engine: Engine, account: Account) -> list[dict[str, Any]]:
    return rows(
        admin_engine,
        "SELECT * FROM follow_ups WHERE agency_id = :a ORDER BY created_at",
        a=account.agency_id,
    )


def reply(client: TestClient, w: World, body: str = "Sure, call me") -> None:
    response = text_in(client, w.phone, body, sid=f"SM-{uuid.uuid4().hex[:12]}")
    assert response.status_code == 200, response.text


def client_submission(
    account: Account,
    candidate_id: str,
    job_id: str,
    clock: Clock,
    *,
    status: SubmissionStatus = SubmissionStatus.APPLIED,
) -> str:
    """A submittal that went out to the client at the test clock's time."""
    submission = Submission(
        id=uuid.uuid4(),
        candidate_id=uuid.UUID(candidate_id),
        job_id=uuid.UUID(job_id),
        end_client="Contoso Health",
        method=ApplyMethod.EMAIL,
        status=status,
        status_changed_at=clock.now,
        applied_at=clock.now,
        applied_by_user_id=uuid.UUID(account.user_id),
        applied_via=AppliedVia.PORTAL,
        created_by_user_id=uuid.UUID(account.user_id),
    )
    with tenant_session(uuid.UUID(account.agency_id)) as db:
        db.add(submission)
        log_activity(
            db,
            actor=Actor.system(),
            action="submission.applied",
            entity_type="submission",
            entity_id=submission.id,
            metadata={},
        )
        db.commit()
    return str(submission.id)


def count_of(counts: Counter[str], key: str) -> int:
    return counts.get(key, 0)
