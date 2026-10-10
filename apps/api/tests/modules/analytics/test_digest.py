"""The weekly recruiting email: who gets it, what it says, and that each owner gets a week once."""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from datetime import time as clock_time

import pytest
from sqlalchemy import text

from app.modules.analytics import digest, tasks
from app.modules.integrations.email_sender import EmailDeliveryError, EmailRejectedError
from tests.modules.analytics.helpers import MONDAY
from tests.support import execute_as_owner, signup


def monday_at_13(days_after: int) -> datetime:
    """A Monday 13:00 UTC, `days_after` days after the dataset's first Monday (the beat's clock)."""
    return datetime.combine(MONDAY + timedelta(days=days_after), clock_time(13), UTC)


# The beat runs on the Monday after week 3, which is the week the email reports.
LAST_WEEK = MONDAY + timedelta(days=14)
NOW = monday_at_13(21)


@pytest.fixture
def mail(monkeypatch: pytest.MonkeyPatch) -> list:
    sent: list = []

    class _Recorder:
        def send(self, message) -> None:
            sent.append(message)

    monkeypatch.setattr(digest, "get_email_sender", lambda: _Recorder())
    return sent


def section(body: str, title: str) -> list[str]:
    """The lines under a heading, up to the next blank line."""
    lines = body.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(title)) + 1
    end = next((i for i in range(start, len(lines)) if not lines[i]), len(lines))
    return lines[start:end]


def markers(admin_engine, owner_id: str | None = None) -> list[dict]:
    with admin_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT entity_type, entity_id, metadata FROM activities"
                " WHERE action = 'analytics.weekly_digest_sent'"
            )
        )
        return [
            {"entity_type": r.entity_type, "entity_id": str(r.entity_id), **r.metadata}
            for r in rows
            if owner_id is None or str(r.entity_id) == owner_id
        ]


def test_the_owner_gets_last_weeks_numbers(client, owner, data, mail):
    assert digest.send_all(now=NOW) == 1

    # Only the owner: Riley and Sam are recruiters.
    assert [message.to for message in mail] == [owner.email]
    message = mail[0]
    assert message.subject == "Your recruiting week: 1 submittals sent"
    body = message.text
    assert body.splitlines()[0] == (
        f"Acme Staffing: recruiting, {LAST_WEEK:%b %d} to {LAST_WEEK + timedelta(days=6):%b %d}"
    )
    # Week 3 of the dataset: J5's two matches, two contacts (c10, c11), c10's reply (c11's came
    # a week later), c10's screen, and S11 (8 days 1h after J3 arrived).
    assert section(body, "Funnel") == [
        "- Matched: 2", "- Contacted: 2", "- Replied: 1", "- Screened: 1",
        "- Submitted: 1", "- Interview: 0", "- Start: 0",
    ]  # fmt: skip
    assert "Time to submit: median 8d 1h over 1 submittals sent (0 within 30 minutes)" in body
    assert "Response rate: Text message 100% (2 of 2), Email n/a (0 of 0)" in body
    # A person with nothing that week is left out: only Riley owns the job S11 went out on.
    assert section(body, "Submittals by recruiter") == ["- Riley Recruiter: 1"]
    assert "Work done" not in body  # nobody logged anything that week
    assert "Jobs with no submittal 24 hours after they arrived: 2" in body
    assert "- Job J9 (Acme):" in body and ", Sam Scout" in body
    assert body.rstrip().endswith("Open the dashboard: http://web.test/analytics")


def test_a_week_is_sent_once_to_each_owner(client, owner, data, mail, admin_engine):
    agency = uuid.UUID(owner.agency_id)
    assert digest.send_for(agency, now=NOW) == 1
    assert digest.send_for(agency, now=NOW) == 0
    assert digest.send_all(now=NOW) == 0

    assert len(mail) == 1
    # One record per owner and week, on the user.
    assert markers(admin_engine) == [
        {
            "entity_type": "user",
            "entity_id": owner.user_id,
            "week_start": str(LAST_WEEK),
            "week_end": str(LAST_WEEK + timedelta(days=6)),
        }
    ]


def test_the_task_runs_the_digest_and_retries_a_temporary_mail_failure(monkeypatch):
    monkeypatch.setattr(digest, "send_all", lambda: 3)
    assert tasks.weekly_digest() == 3
    assert tasks.weekly_digest.autoretry_for == (EmailDeliveryError,)

    def down() -> int:
        raise EmailDeliveryError("provider down")

    monkeypatch.setattr(digest, "send_all", down)
    with pytest.raises(EmailDeliveryError):  # called directly, Celery re-raises instead of retrying
        tasks.weekly_digest()


def test_a_temporary_failure_is_recorded_per_owner_and_the_retry_mails_only_the_rest(
    client, owner, riley, data, admin_engine, monkeypatch
):
    # Riley is made an owner too, so there are two people to mail.
    execute_as_owner(
        admin_engine, "UPDATE users SET role = 'owner' WHERE id = :id", id=riley.user_id
    )
    delivered: list[str] = []
    down = {owner.email}

    class Flaky:
        def send(self, message) -> None:
            if message.to in down:
                raise EmailDeliveryError("temporary")
            delivered.append(message.to)

    monkeypatch.setattr(digest, "get_email_sender", lambda: Flaky())
    agency = uuid.UUID(owner.agency_id)

    # Riley's copy goes out and is recorded; the error then reaches the task, which retries.
    with pytest.raises(EmailDeliveryError):
        digest.send_for(agency, now=NOW)
    assert delivered == [riley.email]
    assert [m["entity_id"] for m in markers(admin_engine)] == [riley.user_id]

    # Through send_all the other agencies would still have been served before the raise.
    down.clear()
    assert digest.send_for(agency, now=NOW) == 1  # the retry: Olivia only
    assert delivered == [riley.email, owner.email]
    assert digest.send_for(agency, now=NOW) == 0
    assert len(markers(admin_engine)) == 2


def test_a_refused_address_is_logged_and_does_not_stop_the_others(
    client, owner, riley, data, admin_engine, monkeypatch
):
    execute_as_owner(
        admin_engine, "UPDATE users SET role = 'owner' WHERE id = :id", id=riley.user_id
    )
    delivered: list[str] = []

    class Refusing:
        def send(self, message) -> None:
            if message.to == owner.email:
                raise EmailRejectedError("no such mailbox")
            delivered.append(message.to)

    monkeypatch.setattr(digest, "get_email_sender", lambda: Refusing())

    assert digest.send_for(uuid.UUID(owner.agency_id), now=NOW) == 1  # no error, no retry
    assert delivered == [riley.email]
    assert [m["entity_id"] for m in markers(admin_engine)] == [riley.user_id]


def test_two_workers_at_once_mail_a_week_once(client, owner, data, monkeypatch):
    """Without the advisory lock both would find no record and both would send."""
    delivered: list[str] = []

    class Slow:
        def send(self, message) -> None:
            time.sleep(0.5)
            delivered.append(message.to)

    monkeypatch.setattr(digest, "get_email_sender", lambda: Slow())
    agency = uuid.UUID(owner.agency_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: digest.send_for(agency, now=NOW), range(2)))

    assert sorted(results) == [0, 1]
    assert delivered == [owner.email]


def test_the_week_the_beat_reports_is_the_last_full_one(client, owner, data, mail):
    """Run on the Monday after the dataset's first week: that week is what gets reported."""
    on_the_monday = monday_at_13(7)

    assert digest.send_for(uuid.UUID(owner.agency_id), now=on_the_monday) == 1
    assert digest.send_for(uuid.UUID(owner.agency_id), now=on_the_monday) == 0
    assert "Matched: 7" in mail[0].text and "Submitted: 5" in mail[0].text
    # Work done that week, as messages queued, matches reviewed, submittals made and approved:
    # Riley 7, 2 (a third review was in week 2), 3, 2; Sam 1, 1 (the call to c6; c9's was in
    # week 2), 1, 0.
    assert section(mail[0].text, "Work done") == [
        "- Riley Recruiter: 7, 2, 3, 2",
        "- Sam Scout: 1, 1, 1, 0",
    ]

    # A week with nothing in it sends nothing.
    assert digest.send_for(uuid.UUID(owner.agency_id), now=monday_at_13(7 * 6)) == 0


def test_an_agency_with_no_activity_gets_nothing(client, owner, mail):
    assert digest.send_all(now=NOW) == 0
    assert mail == []


def test_an_agency_with_recruitment_off_gets_nothing(client, owner, data, mail, admin_engine):
    execute_as_owner(
        admin_engine,
        "UPDATE agencies SET settings = settings || '{\"recruitment_enabled\": false}'"
        " WHERE id = :id",
        id=owner.agency_id,
    )

    assert digest.send_all(now=NOW) == 0
    assert digest.send_for(uuid.UUID(owner.agency_id), now=NOW) == 0
    assert mail == []


def test_every_agency_is_its_own(client, owner, data, mail):
    signup(client, agency_name="Rival Staffing", name="Rowan Rival")

    assert digest.send_all(now=NOW) == 1  # the rival has no activity

    assert [message.to for message in mail] == [owner.email]
    assert "Rival" not in mail[0].text


def test_one_agency_failing_doesnt_stop_the_others(client, owner, data, mail, monkeypatch):
    real = digest.send_for
    other = signup(client, agency_name="Other Staffing", name="Olga Other")

    def flaky(agency_id, **kwargs):
        if str(agency_id) == other.agency_id:
            raise RuntimeError("mail server down")
        return real(agency_id, **kwargs)

    monkeypatch.setattr(digest, "send_for", flaky)

    assert digest.send_all(now=NOW) == 1
    assert [message.to for message in mail] == [owner.email]


def test_a_temporary_failure_in_one_agency_still_serves_the_rest_before_it_retries(
    client, owner, data, mail, monkeypatch
):
    real = digest.send_for
    other = signup(client, agency_name="Other Staffing", name="Olga Other")

    def flaky(agency_id, **kwargs):
        if str(agency_id) == other.agency_id:
            raise EmailDeliveryError("provider down")
        return real(agency_id, **kwargs)

    monkeypatch.setattr(digest, "send_for", flaky)

    with pytest.raises(EmailDeliveryError):
        digest.send_all(now=NOW)
    assert [message.to for message in mail] == [owner.email]


def test_the_beat_runs_the_digest_on_monday_with_the_bench_clock():
    from app.workers.schedules import BEAT_SCHEDULE

    entry = BEAT_SCHEDULE["analytics.weekly_digest"]
    assert entry["task"] == "analytics.weekly_digest"
    assert entry["schedule"] == BEAT_SCHEDULE["bench.weekly_digest"]["schedule"]
