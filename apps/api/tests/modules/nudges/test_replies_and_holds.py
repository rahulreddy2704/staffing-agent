"""The reply hook runs for every reply (never failing one), nudges held for quiet hours are
called back when their reason to send goes, and ghosting counts only nudges that went out."""

from datetime import timedelta

from app.modules.integrations.sms_sender import SmsRejectedError
from app.modules.outreach import delivery
from tests.modules.nudges.helpers import nudge_messages, reply, rules, run, steps, tasks, world
from tests.modules.outreach.helpers import (
    candidates,
    contact,
    matched_job,
    ready,
    rows,
    text_in,
)
from tests.support import API, signup

H = timedelta(hours=1)


def stored_replies(admin_engine, w) -> int:
    found = rows(
        admin_engine,
        "SELECT count(*) n FROM outreach_messages WHERE agency_id = :a AND direction = 'inbound'",
        a=w.owner.agency_id,
    )
    return found[0]["n"]


def test_every_reply_is_stored_and_a_second_stop_still_works(client, sent, clock, admin_engine):
    """The hook runs for each reply; a second one must neither fail nor block a STOP."""
    w = world(client, admin_engine)
    run(w.owner, clock, 25 * H)  # nudge 1 went out
    for body in ("Who is this?", "Hello?", "STOP"):
        clock.now += H
        reply(client, w, body)
    assert stored_replies(admin_engine, w) == 3
    suppressed = rows(
        admin_engine, "SELECT address FROM contact_suppressions WHERE lifted_at IS NULL"
    )
    assert [r["address"] for r in suppressed] == [w.phone]
    stops = [s for s in steps(admin_engine, w.owner) if s["status"] == "cancelled"]
    assert [(s["step"], s["reason"]) for s in stops] == [(2, "replied")]  # recorded once


def test_a_reply_after_a_skipped_step_is_stored(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    response = client.patch(
        f"{API}/outreach/settings",
        json={"daily_limit": 1, "weekly_limit": 1},
        headers=w.owner.headers,
    )
    assert response.status_code == 200, response.text
    assert run(w.owner, clock, 25 * H) == {"skipped": 1}  # step 1 skipped: the limit
    reply(client, w, "Who is this?")
    reply(client, w, "Hello?")
    assert stored_replies(admin_engine, w) == 2


def test_a_reply_after_the_engine_cancelled_a_step_is_stored(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    run(w.owner, clock, 25 * H)  # nudge 1 fired
    patched = client.patch(
        f"{API}/jobs/{w.job['id']}", json={"status": "filled"}, headers=w.owner.headers
    )
    assert patched.status_code == 200, patched.text
    assert run(w.owner, clock, 30 * H) == {"cancelled": 1}  # the engine cancels step 2
    response = text_in(client, w.phone, "Who is this?", sid="SM-late-reply")
    assert response.status_code == 200, response.text
    assert stored_replies(admin_engine, w) == 1


def test_a_failing_reply_hook_never_blocks_the_reply(
    client, sent, clock, admin_engine, monkeypatch
):
    def broken(*args, **kwargs):
        raise RuntimeError("nudges are broken")

    monkeypatch.setattr("app.modules.nudges.actions.candidate_replied", broken)
    w = world(client, admin_engine)
    reply(client, w, "STOP")
    assert stored_replies(admin_engine, w) == 1
    suppressed = rows(admin_engine, "SELECT address FROM contact_suppressions")
    assert [r["address"] for r in suppressed] == [w.phone]


def test_a_nudge_held_for_quiet_hours_is_called_back_when_its_job_fills(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine)
    clock.now = (clock.now + timedelta(days=2)).replace(hour=3)
    run(w.owner, clock)
    (message,) = nudge_messages(admin_engine, w.owner)
    assert message["status"] == "scheduled"
    client.patch(f"{API}/jobs/{w.job['id']}", json={"status": "filled"}, headers=w.owner.headers)

    run(w.owner, clock, timedelta(minutes=5))  # the next beat
    (message,) = nudge_messages(admin_engine, w.owner)
    assert message["status"] == "failed" and "job closed" in message["error"]
    assert [(s["status"], s["reason"]) for s in steps(admin_engine, w.owner)] == [
        ("cancelled", "job_closed")
    ]
    clock.now += 14 * H
    delivery.dispatch_due(clock.now)
    assert len(sent.sms) == 1  # it never went out


def test_ghosting_counts_only_nudges_that_went_out(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    sent.sms_error = SmsRejectedError("not deliverable", code=30006)
    run(w.owner, clock, 25 * H)
    run(w.owner, clock, 25 * H)
    run(w.owner, clock, 100 * H)
    messages = nudge_messages(admin_engine, w.owner)
    assert len(messages) == 2 and {m["status"] for m in messages} == {"failed"}
    assert not tasks(admin_engine, w.owner)  # nobody received them, so nobody ghosted


def test_subjects_that_are_not_due_dont_crowd_out_those_that_are(
    client, sent, clock, admin_engine, monkeypatch
):
    """The batch holds 200 oldest subjects. A sequence inside its repeat gap is left out in
    SQL, so a newer subject that is due still gets its turn."""
    monkeypatch.setattr("app.modules.nudges.discovery.BATCH", 1)
    owner = signup(client)
    ready(client, owner)
    rules(client, owner)
    candidates(owner, 2)
    job = matched_job(client, owner)
    contact(client, owner, job["id"], top_n=2)  # two messages, both due together
    assert run(owner, clock, 25 * H) == {"fired": 1}  # one per run, the oldest first
    # The first is now inside its repeat gap; the second, not the first again, gets its turn.
    assert run(owner, clock, timedelta(minutes=5)) == {"fired": 1}
    assert len({m["to_address"] for m in nudge_messages(admin_engine, owner)}) == 2
