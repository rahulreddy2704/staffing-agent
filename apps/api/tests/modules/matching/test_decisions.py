"""A recruiter's decisions on matches: shortlist, reject with a reason, contact, undo."""

import uuid

import pytest
from sqlalchemy import text

from app.core.tenancy import tenant_session
from tests.modules.matching.helpers import active_job, add_candidate, matches
from tests.support import API, activity_rows, invite_and_accept, signup

JAVA = ["Java", "Spring Boot", "PostgreSQL"]


@pytest.fixture
def world(client):
    owner = signup(client)
    candidate = add_candidate(owner, "Uma Match", skills=JAVA, sms_opt_in=True)
    job = active_job(client, owner)
    [match] = matches(client, owner, job["id"])["items"]
    return owner, job, match, candidate


def patch(client, account, match_id, **body):
    return client.patch(f"{API}/matches/{match_id}", json=body, headers=account.headers)


def contact(client, account, match_id, channel):
    return client.post(
        f"{API}/matches/{match_id}/contacted", json={"channel": channel}, headers=account.headers
    )


def test_shortlist_and_undo(client, world, admin_engine):
    owner, job, match, candidate = world
    recruiter = invite_and_accept(client, owner)
    response = patch(client, recruiter, match["id"], status="shortlisted")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "shortlisted"
    assert body["decided_by"]["name"] == "Riley Recruiter"
    assert body["decided_at"] is not None

    listing = matches(client, owner, job["id"], status="shortlisted")
    assert listing["total"] == 1 and listing["counts"]["shortlisted"] == 1
    assert matches(client, owner, job["id"], status="new")["total"] == 0

    assert patch(client, recruiter, match["id"], status="new").json()["status"] == "new"
    rows = [r for r in activity_rows(admin_engine, owner.agency_id) if r["entity_type"] == "match"]
    assert sorted(r["action"] for r in rows) == ["match.reset", "match.shortlisted"]
    assert rows[0]["metadata"]["job_title"] == "Senior Java Developer"
    assert rows[0]["metadata"]["candidate_id"] == candidate
    # The activity log holds no candidate name.
    assert "Uma" not in str([r["metadata"] for r in rows])


def test_the_same_decision_twice_writes_nothing(client, world, admin_engine):
    owner, _, match, _ = world
    patch(client, owner, match["id"], status="shortlisted")
    before = len(activity_rows(admin_engine, owner.agency_id))
    assert patch(client, owner, match["id"], status="shortlisted").status_code == 200
    assert len(activity_rows(admin_engine, owner.agency_id)) == before


def test_rejecting_needs_a_reason_and_other_needs_a_note(client, world):
    owner, _, match, _ = world
    response = patch(client, owner, match["id"], status="rejected")
    assert response.status_code == 400
    assert response.json()["detail"] == "Choose why the candidate isn't a fit."
    response = patch(client, owner, match["id"], status="rejected", rejection_reason="other")
    assert response.status_code == 400

    response = patch(
        client, owner, match["id"], status="rejected", rejection_reason="rate_too_high",
        rejection_note="Asked for $95/hr",
    )  # fmt: skip
    assert response.status_code == 200
    assert (response.json()["rejection_reason"], response.json()["rejection_note"]) == (
        "rate_too_high", "Asked for $95/hr",
    )  # fmt: skip
    # Moving back to new clears the reason.
    cleared = patch(client, owner, match["id"], status="new").json()
    assert (cleared["rejection_reason"], cleared["rejection_note"]) == (None, None)


def test_contacted_is_recorded_on_the_match_and_the_candidate(client, world):
    owner, _, match, candidate = world
    response = contact(client, owner, match["id"], "phone")
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["contact_channel"]) == ("contacted", "phone")
    assert body["candidate"]["last_contacted_at"] is not None
    profile = client.get(f"{API}/candidates/{candidate}", headers=owner.headers).json()
    assert profile["last_contacted_at"] == body["contacted_at"]
    timeline = client.get(f"{API}/candidates/{candidate}/activity", headers=owner.headers).json()
    assert timeline["items"][0]["action"] == "match.contacted"


def test_opt_outs_and_missing_details_block_a_contact(client):
    owner = signup(client)
    add_candidate(owner, "Vic OptOut", skills=JAVA, email_opt_out=True, sms_opt_in=True)
    add_candidate(owner, "Wen NoSms", skills=JAVA, sms_opt_in=False)
    job = active_job(client, owner)
    by_name = {
        i["candidate"]["full_name"]: i["id"] for i in matches(client, owner, job["id"])["items"]
    }

    response = contact(client, owner, by_name["Vic OptOut"], "email")
    assert (response.status_code, response.json()["detail"]) == (
        400, "This candidate opted out of email.",
    )  # fmt: skip
    response = contact(client, owner, by_name["Wen NoSms"], "sms")
    assert (response.status_code, response.json()["detail"]) == (
        400, "This candidate hasn't agreed to text messages.",
    )  # fmt: skip
    assert contact(client, owner, by_name["Wen NoSms"], "email").status_code == 200

    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        db.execute(text("UPDATE candidates SET phones = '{}'"))
        db.commit()
    response = contact(client, owner, by_name["Vic OptOut"], "phone")
    assert response.json()["detail"] == "There's no phone number on file for this candidate."


def test_unknown_fields_and_statuses_are_refused(client, world):
    owner, _, match, _ = world
    assert patch(client, owner, match["id"], status="contacted").status_code == 422
    assert patch(client, owner, match["id"], status="new", score=100).status_code == 422
    assert contact(client, owner, match["id"], "fax").status_code == 422
