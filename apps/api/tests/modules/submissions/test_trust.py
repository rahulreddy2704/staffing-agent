"""The trust trail: what a submission's send recorded, shown from the audit log.

Each test here is one line of the four guarantees in docs/PROJECT_PLAN.md (section 1,
"Four guarantees"), or the recording behind one of them.
"""

from types import SimpleNamespace

import pytest

from app.modules.submissions import prepared
from tests.modules.sources.helpers import create_source, email_source
from tests.modules.submissions.helpers import (
    applied,
    apply,
    bench_consultant,
    connect_mailbox,
    requirement,
    set_job,
)
from tests.support import API, execute_as_owner, signup


@pytest.fixture
def passed_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    """BS4 verified the pair: the checks passed when the profile went out."""
    passed = SimpleNamespace(status="passed", blocking=[], tailored_resume_id=None)
    monkeypatch.setattr(prepared, "readiness", lambda db, **_: passed)


def trail(client, account, submission_id: str) -> dict:
    response = client.get(f"{API}/submissions/{submission_id}/trust", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_the_trail_shows_source_verification_duplicate_check_and_who_sent_it(
    client, owner, passed_checks
):
    job = requirement(client, owner)
    sent = applied(client, owner, job["id"], bench_consultant(owner))

    body = trail(client, owner, sent["id"])

    assert body["sent"] is True
    assert body["sent_by"] == sent["applied_by"]["name"]
    assert body["via"] == "portal"
    assert body["source"] == "Pasted by recruiter"
    assert body["verification"] == "passed"
    assert body["duplicate_check"] == "clear"
    applied_event = next(
        event for event in body["events"] if event["action"] == "submission.applied"
    )
    assert applied_event["actor"] == sent["applied_by"]["name"]
    assert applied_event["detail"] == {
        "via": "portal",
        "method": "email",
        "source": "Pasted by recruiter",
        "verification": "passed",
        "duplicate_check": "clear",
    }


def test_a_fetched_requirement_shows_the_name_of_its_source(
    client, owner, passed_checks, admin_engine
):
    job = requirement(client, owner)
    source = create_source(client, owner, email_source(name="Vendor inbox"))
    set_job(admin_engine, job["id"], source_id=source["id"])
    sent = applied(client, owner, job["id"], bench_consultant(owner))

    assert trail(client, owner, sent["id"])["source"] == "Vendor inbox"


def test_nothing_is_sent_until_someone_clicks_send(client, owner, smtp):
    job = requirement(client, owner)
    response = apply(client, owner, job["id"], bench_consultant(owner))
    submission_id = response.json()["submission"]["id"]

    body = trail(client, owner, submission_id)

    assert body["sent"] is False
    assert body["sent_by"] is None
    assert body["verification"] is None
    assert body["duplicate_check"] is None
    assert [event["action"] for event in body["events"]] == ["submission.created"]
    assert smtp.sent == []


def test_a_send_recorded_before_this_change_says_not_recorded(
    client, owner, passed_checks, admin_engine
):
    job = requirement(client, owner)
    sent = applied(client, owner, job["id"], bench_consultant(owner))
    execute_as_owner(
        admin_engine,
        "UPDATE activities SET metadata = '{}'::jsonb "
        "WHERE entity_id = :id AND action = 'submission.applied'",
        id=sent["id"],
    )

    body = trail(client, owner, sent["id"])

    assert body["sent"] is True
    assert body["source"] is None
    assert body["verification"] is None
    assert body["duplicate_check"] is None


def test_an_email_send_records_the_same_trail(client, owner, passed_checks, smtp):
    connect_mailbox(client, owner)
    job = requirement(client, owner)
    submission_id = apply(
        client, owner, job["id"], bench_consultant(owner), rate_submitted=65
    ).json()["submission"]["id"]

    sent = client.post(
        f"{API}/submissions/{submission_id}/email",
        json={
            "to": "srikanth@rivulettech.example",
            "subject": "Senior Java Developer – Ravi Kumar – H1B",
            "body": "Hi Srikanth,\n\nPlease find attached the resume of Ravi Kumar.",
        },
        headers=owner.headers,
    )
    assert sent.status_code == 202, sent.text
    assert len(smtp.sent) == 1

    body = trail(client, owner, submission_id)
    sender = client.get(f"{API}/submissions/{submission_id}", headers=owner.headers).json()
    assert body["sent"] is True
    assert body["via"] == "email"
    assert body["sent_by"] == sender["applied_by"]["name"]
    assert (body["source"], body["verification"], body["duplicate_check"]) == (
        "Pasted by recruiter",
        "passed",
        "clear",
    )
    email_event = next(
        event for event in body["events"] if event["action"] == "submission.email_sent"
    )
    assert email_event["detail"]["recipient"] == "srikanth@rivulettech.example"


def test_another_agency_cannot_read_the_trail(client, owner, passed_checks):
    job = requirement(client, owner)
    sent = applied(client, owner, job["id"], bench_consultant(owner))
    other = signup(client, agency_name="Other Staffing")

    response = client.get(f"{API}/submissions/{sent['id']}/trust", headers=other.headers)

    assert response.status_code == 404
