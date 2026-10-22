"""Done-when: a recruiter can contact 20 candidates in one click. Plus channel choice, skip
reasons, quiet hours, limits, personalization and the email compliance footer."""

import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from app.modules.outreach import delivery
from app.modules.outreach.personalize import PersonalNoteOutput
from tests.modules.matching.helpers import add_candidate
from tests.modules.outreach.helpers import (
    AGENCY_NUMBER,
    JAVA,
    POSTAL,
    candidates,
    contact,
    matched_job,
    messages,
    ready,
    rows,
)
from tests.support import API, actions, signup


def test_twenty_candidates_are_contacted_in_one_click(client, sent, admin_engine):
    owner = signup(client)
    ready(client, owner)
    candidates(owner, 25)
    job = matched_job(client, owner)

    plan = contact(client, owner, job["id"], top_n=20, dry_run=True)
    assert plan["batch_id"] is None and plan["counts"]["sms"] == 20
    assert messages(admin_engine, owner.agency_id) == []  # a dry run writes nothing

    result = contact(client, owner, job["id"], top_n=20)
    assert result["counts"] == {"sms": 20, "email": 0, "scheduled": 0, "skipped": 0}
    assert len(sent.sms) == 20
    first = sent.sms[0]
    assert first.sender == AGENCY_NUMBER
    assert "Acme Staffing" in first.body and first.body.endswith("Reply STOP to opt out.")
    assert "Hi Casey" in first.body and "Senior Java Developer" in first.body
    assert "{{" not in first.body
    stored = messages(admin_engine, owner.agency_id)
    assert {m["status"] for m in stored} == {"sent"}
    listing = client.get(f"{API}/jobs/{job['id']}/matches", headers=owner.headers).json()
    assert listing["counts"]["contacted"] == 20
    contacted = [m for m in listing["items"] if m["status"] == "contacted"]
    assert {m["contact_channel"] for m in contacted} == {"sms"}
    assert actions(admin_engine, owner.agency_id).count("outreach_message.sent") == 20

    # The same click again skips everyone already contacted about this job.
    again = contact(client, owner, job["id"], top_n=25, dry_run=True)
    reasons = [e["block_reason"] for e in again["entries"] if e["channel"] is None]
    assert reasons.count("already_contacted") == 0  # contacted matches aren't "top N" any more
    assert again["counts"]["sms"] == 5


def test_channel_follows_consent_and_skips_say_why(client, sent, admin_engine):
    owner = signup(client)
    ready(client, owner)
    texting = add_candidate(owner, "Text Able", skills=JAVA, sms_opt_in=True)
    emailing = add_candidate(owner, "Mail Only", skills=JAVA, sms_opt_in=False)
    add_candidate(owner, "Do Not", skills=JAVA, sms_opt_in=True, status="do_not_use")
    job = matched_job(client, owner)
    plan = contact(client, owner, job["id"], dry_run=True)
    by_name = {e["candidate"]["full_name"]: e for e in plan["entries"]}
    assert by_name["Text Able"]["channel"] == "sms"
    assert by_name["Mail Only"]["channel"] == "email"
    assert "Do Not" not in by_name  # matching already leaves out do-not-use candidates

    only_sms = contact(client, owner, job["id"], channel="sms", dry_run=True)
    skipped = {e["candidate"]["id"]: e for e in only_sms["entries"] if e["channel"] is None}
    assert skipped[emailing]["block_reason"] == "no_consent"
    assert skipped[emailing]["block_text"] == "This candidate hasn't agreed to text messages."

    contact(client, owner, job["id"])
    assert [m.to for m in sent.sms] == [
        rows(admin_engine, "SELECT phones[1] p FROM candidates WHERE id=:i", i=texting)[0]["p"]
    ]
    assert len(sent.email) == 1
    email = sent.email[0]
    assert email.reply_to.startswith("reply+") and email.reply_to.endswith(
        "@inbound.staffpilot.local"
    )
    assert POSTAL in email.text and "/u/" in email.text
    assert email.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert "Olivia Owner at Acme Staffing" in email.from_address


def test_email_waits_for_the_postal_address(client, sent):
    owner = signup(client)
    ready(client, owner, postal_address="")
    add_candidate(owner, "Mail Only", skills=JAVA)
    job = matched_job(client, owner)
    plan = contact(client, owner, job["id"], dry_run=True)
    assert plan["entries"][0]["block_reason"] == "no_postal_address"
    response = client.post(f"{API}/jobs/{job['id']}/outreach", json={}, headers=owner.headers)
    assert response.status_code == 400


def test_texts_wait_out_quiet_hours(client, sent, clock, admin_engine):
    owner = signup(client)
    ready(client, owner)
    candidates(owner, 2, state="TX")
    job = matched_job(client, owner)
    clock.now = clock.now.replace(hour=8)  # 3 am in Texas
    result = contact(client, owner, job["id"])
    assert result["counts"]["scheduled"] == 2 and sent.sms == []
    send_after = messages(admin_engine, owner.agency_id)[0]["send_after"]
    # Texas spans Central and Mountain time, so the text waits for 8 am in both.
    assert send_after.astimezone(ZoneInfo("America/Denver")).hour == 8

    clock.now = send_after + timedelta(minutes=1)
    assert delivery.dispatch_due(clock.now) == 2
    assert len(sent.sms) == 2
    assert {m["status"] for m in messages(admin_engine, owner.agency_id)} == {"sent"}


def test_per_candidate_limits(client, sent):
    owner = signup(client)
    ready(client, owner, daily_limit=1)
    candidates(owner, 1)
    first = matched_job(client, owner)
    second = matched_job(client, owner, title="Java Engineer")
    contact(client, owner, first["id"])
    plan = contact(client, owner, second["id"], dry_run=True)
    assert plan["entries"][0]["block_reason"] == "limit_reached"


def test_agency_sms_quota_blocks_delivery(client, sent, admin_engine, monkeypatch):
    owner = signup(client)
    ready(client, owner)
    candidates(owner, 1)
    job = matched_job(client, owner)
    monkeypatch.setattr("app.modules.billing.usage.check", lambda *args: False)

    contact(client, owner, job["id"])

    assert sent.sms == []
    [message] = messages(admin_engine, owner.agency_id)
    assert message["status"] == "blocked"
    assert message["block_reason"] == "limit_reached"


def test_a_grounded_ai_note_is_added_and_an_invented_one_dropped(client, sent, llm):
    owner = signup(client)
    ready(client, owner)
    add_candidate(owner, "Casey Tester", skills=JAVA, sms_opt_in=True, years=6)
    add_candidate(owner, "Riley Tester", skills=JAVA, sms_opt_in=True, years=6)
    job = matched_job(client, owner)
    notes = iter(
        [
            PersonalNoteOutput(note="Your Spring Boot work stood out.", evidence=["Spring Boot"]),
            PersonalNoteOutput(note="Your 12 years of Kafka stood out.", evidence=["Kafka"]),
        ]
    )
    llm.handler = lambda text: next(notes)
    contact(client, owner, job["id"])
    bodies = sorted(m.body for m in sent.sms)
    assert any("Your Spring Boot work stood out." in b for b in bodies)
    assert not any("Kafka" in b for b in bodies)
    assert "Casey" not in llm.calls[0]["text"]  # the AI never sees the name


def test_one_candidate_from_the_contact_sheet(client, sent, llm):
    owner = signup(client)
    ready(client, owner)
    add_candidate(owner, "Casey Tester", skills=JAVA, sms_opt_in=True)
    job = matched_job(client, owner)
    match = client.get(f"{API}/jobs/{job['id']}/matches", headers=owner.headers).json()["items"][0]
    draft = client.post(
        f"{API}/matches/{match['id']}/outreach/draft",
        json={"channel": "sms"},
        headers=owner.headers,
    ).json()
    assert draft["personalized"] is False and "Hi Casey" in draft["body"]
    response = client.post(
        f"{API}/matches/{match['id']}/outreach",
        json={"channel": "sms", "body": "Hi Casey, quick question about a Java role."},
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    assert sent.sms[0].body.startswith("Acme Staffing: Hi Casey, quick question")
    by_email = client.post(
        f"{API}/matches/{match['id']}/outreach", json={"channel": "email"}, headers=owner.headers
    )
    assert by_email.status_code == 201, by_email.text
    assert sent.email[0].subject == "Senior Java Developer opportunity"


def test_a_template_needs_the_job_values_it_uses(client, sent):
    owner = signup(client)
    ready(client, owner)
    candidates(owner, 1)
    job = matched_job(client, owner, pay_rate_max=None, rate_unit=None)
    template = client.post(
        f"{API}/outreach/templates",
        json={"name": "Rate", "channel": "sms", "body": "Hi {{first_name}}, {{rate}} role."},
        headers=owner.headers,
    ).json()
    response = client.post(
        f"{API}/jobs/{job['id']}/outreach",
        json={"sms_template_id": template["id"]},
        headers=owner.headers,
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "The template uses {{rate}}, but the job has no pay rate."


def test_two_texts_queued_for_the_same_candidate_and_job_go_out_once(
    client, sent, admin_engine, monkeypatch
):
    """A double click: both messages are queued before either is sent."""
    owner = signup(client)
    ready(client, owner)
    candidates(owner, 1)
    job = matched_job(client, owner)
    match = client.get(f"{API}/jobs/{job['id']}/matches", headers=owner.headers).json()["items"][0]
    monkeypatch.setattr("app.modules.outreach.sending.enqueue_send", lambda *args: None)
    for _ in range(2):
        response = client.post(
            f"{API}/matches/{match['id']}/outreach", json={"channel": "sms"}, headers=owner.headers
        )
        assert response.status_code == 201, response.text
    first, second = messages(admin_engine, owner.agency_id)
    assert first["status"] == second["status"] == "queued"

    # Even when the later one is picked up first, only the earlier one goes out.
    agency_id = uuid.UUID(str(owner.agency_id))
    delivery.send_message(agency_id, second["id"])
    delivery.send_message(agency_id, first["id"])
    assert len(sent.sms) == 1
    after = {m["id"]: m for m in messages(admin_engine, owner.agency_id)}
    assert after[second["id"]]["status"] == "blocked"
    assert after[second["id"]]["block_reason"] == "already_contacted"
    assert after[first["id"]]["status"] == "sent"
