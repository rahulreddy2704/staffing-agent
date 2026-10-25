"""The vendor step before Apply: the message, the order of the steps, and the Apply gate."""

from tests.modules.matching.helpers import active_job
from tests.modules.requirements.helpers import paste, posting
from tests.modules.submissions.helpers import apply, bench_consultant, confirm_vendor
from tests.support import API, actions, signup


def raw_requirement(client, account, title="Senior Java Developer"):
    """A requirement as the vendor sent it, with the vendor step not started."""
    text = posting(
        title,
        client="Harrowgate Financial Services",
        vendor="Rivulet Tech Solutions",
        contact="srikanth@rivulettech.example",
        location="Charlotte, NC (Hybrid)",
    )
    return paste(client, account, text)


def state(client, account, job_id):
    response = client.get(f"{API}/requirements/{job_id}/vendor-contact", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def step(client, account, job_id, name, body=None):
    return client.post(
        f"{API}/requirements/{job_id}/vendor-contact/{name}", json=body, headers=account.headers
    )


def test_a_new_requirement_is_not_contacted_and_offers_a_message_to_copy(client):
    owner = signup(client)
    job = raw_requirement(client, owner)

    found = state(client, owner, job["id"])
    assert found["status"] == "not_contacted"
    assert found["apply_unlocked"] is False
    assert found["vendor_email"] == "srikanth@rivulettech.example"
    assert "Senior Java Developer" in found["template"]["subject"]
    assert "Harrowgate Financial Services" in found["template"]["body"]
    assert "Charlotte" in found["template"]["body"]


def test_apply_stays_locked_until_the_vendor_confirms(client):
    owner = signup(client)
    job = raw_requirement(client, owner)
    candidate_id = bench_consultant(owner)

    locked = apply(client, owner, job["id"], candidate_id, rate_submitted=65, rtr_confirmed=True)
    assert locked.status_code == 400
    assert "Confirm with the vendor" in locked.json()["detail"]

    confirm_vendor(client, owner, job["id"])
    # The consultant's own checks (location, consent) may still refuse; the vendor gate must not.
    unlocked = apply(client, owner, job["id"], candidate_id, rate_submitted=65, rtr_confirmed=True)
    assert "Confirm with the vendor" not in unlocked.text


def test_the_steps_must_happen_in_order(client):
    owner = signup(client)
    job = raw_requirement(client, owner)
    job_id = job["id"]

    assert step(client, owner, job_id, "replied", {}).status_code == 409
    assert step(client, owner, job_id, "confirm").status_code == 409

    assert (
        step(client, owner, job_id, "emailed", {"subject": "Hi", "body": "Still open?"}).status_code
        == 200
    )
    assert step(client, owner, job_id, "confirm").status_code == 409

    assert step(client, owner, job_id, "replied", {"note": "Open"}).status_code == 200
    assert (
        step(client, owner, job_id, "emailed", {"subject": "Hi", "body": "Again"}).status_code
        == 409
    )
    assert step(client, owner, job_id, "confirm").status_code == 200
    assert state(client, owner, job_id)["status"] == "confirmed_open"


def test_the_sent_message_and_the_reply_are_kept_and_each_step_is_logged(client, admin_engine):
    owner = signup(client)
    job = raw_requirement(client, owner)
    step(client, owner, job["id"], "emailed", {"subject": "Still open?", "body": "Is it open?"})
    step(client, owner, job["id"], "replied", {"note": "Rate is open"})
    step(client, owner, job["id"], "confirm")

    found = state(client, owner, job["id"])
    assert found["sent_subject"] == "Still open?"
    assert found["sent_body"] == "Is it open?"
    assert found["reply_note"] == "Rate is open"
    assert found["confirmed_at"] is not None and found["apply_unlocked"] is True
    logged = actions(admin_engine, owner.agency_id)
    assert {"vendor_contact.emailed", "vendor_contact.replied", "vendor_contact.confirmed"} <= set(
        logged
    )


def test_the_step_is_for_vendor_requirements_only(client):
    owner = signup(client)
    job = active_job(client, owner)
    response = client.get(f"{API}/requirements/{job['id']}/vendor-contact", headers=owner.headers)
    assert response.status_code == 404


def test_another_agency_cannot_see_or_move_the_step(client):
    owner = signup(client)
    other = signup(client)
    job = raw_requirement(client, owner)
    assert (
        client.get(
            f"{API}/requirements/{job['id']}/vendor-contact", headers=other.headers
        ).status_code
        == 404
    )
    assert (
        step(client, other, job["id"], "emailed", {"subject": "x", "body": "y"}).status_code == 404
    )
