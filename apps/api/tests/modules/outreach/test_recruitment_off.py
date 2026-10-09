"""With Recruitment turned off an agency's outreach tasks do nothing, and its held messages wait
for the switch to come back on (they don't pile up in the dispatcher's batch)."""

from datetime import timedelta

from app.modules.outreach import delivery, tasks
from tests.modules.outreach.helpers import (
    candidates,
    contact,
    matched_job,
    messages,
    phone_of,
    ready,
    rows,
    text_in,
)
from tests.support import API, execute_as_owner, signup


def switch(client, account, value: bool) -> None:
    response = client.patch(
        f"{API}/agency/settings", json={"recruitment_enabled": value}, headers=account.headers
    )
    assert response.status_code == 200, response.text


def test_held_texts_are_not_dispatched_or_sent_while_it_is_off(client, sent, clock, admin_engine):
    owner = signup(client)
    ready(client, owner)
    candidates(owner, 1, state="TX")
    job = matched_job(client, owner)
    clock.now = clock.now.replace(hour=8)  # 3 am in Texas: the text is held
    contact(client, owner, job["id"])
    [message] = messages(admin_engine, owner.agency_id)
    assert message["status"] == "scheduled"
    clock.now = message["send_after"] + timedelta(minutes=1)

    switch(client, owner, False)
    assert delivery.dispatch_due(clock.now) == 0
    # A send task that was already queued does nothing either.
    execute_as_owner(
        admin_engine, "UPDATE outreach_messages SET status = 'queued', send_after = NULL"
    )
    tasks.send_message(owner.agency_id, str(message["id"]))
    assert sent.sms == []
    assert messages(admin_engine, owner.agency_id)[0]["status"] == "queued"

    switch(client, owner, True)
    tasks.send_message(owner.agency_id, str(message["id"]))
    assert len(sent.sms) == 1
    assert messages(admin_engine, owner.agency_id)[0]["status"] == "sent"


def test_replies_are_still_read_while_it_is_off(client, sent, admin_engine):
    owner = signup(client)
    ready(client, owner)
    [candidate_id] = candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    phone = phone_of(admin_engine, candidate_id)

    switch(client, owner, False)
    assert text_in(client, phone, "Yes, I'm interested", sid="SM-off-1").status_code == 200
    [reply] = [m for m in messages(admin_engine, owner.agency_id) if m["direction"] == "inbound"]
    assert reply["label"] == "interested"  # read, so an opt-out in words would be recorded too


def test_stop_is_recorded_while_it_is_off(client, sent, admin_engine):
    owner = signup(client)
    ready(client, owner)
    [candidate_id] = candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    phone = phone_of(admin_engine, candidate_id)

    switch(client, owner, False)
    assert text_in(client, phone, "STOP", sid="SM-off-stop").status_code == 200
    [row] = rows(admin_engine, "SELECT sms_opt_in FROM candidates WHERE id = :i", i=candidate_id)
    assert row["sms_opt_in"] is False
