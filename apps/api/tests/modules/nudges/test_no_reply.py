"""Done-when (rule 1): a candidate who doesn't answer is nudged on schedule, the nudge goes
through outreach's send path, the sequence stops when they reply, and it all shows up in the
timeline. Also: spacing, the repeat limit, idempotency, quiet hours, opt-outs, limits and the
conditions that end a sequence."""

import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core.tenancy import tenant_session
from app.modules.nudges import discovery, engine
from app.modules.nudges.models import NudgeRule, Trigger
from app.modules.outreach import delivery
from tests.modules.nudges.helpers import (
    nudge_messages,
    reply,
    run,
    set_rule,
    steps,
    tasks,
    world,
)
from tests.modules.outreach.helpers import messages, rows
from tests.support import API, actions, execute_as_owner

H = timedelta(hours=1)


def test_a_nudge_goes_out_after_24_hours_and_not_before(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    assert len(sent.sms) == 1

    assert not run(w.owner, clock, 23 * H)
    assert len(sent.sms) == 1 and steps(admin_engine, w.owner) == []

    assert run(w.owner, clock, 2 * H) == {"fired": 1}
    assert len(sent.sms) == 2
    nudge = sent.sms[1]
    assert nudge.to == w.phone and nudge.sender == "+15125550100"
    assert "Casey0" in nudge.body and "Senior Java Developer" in nudge.body
    assert "{{" not in nudge.body
    (step,) = steps(admin_engine, w.owner)
    assert (step["trigger"], step["step"], step["status"]) == ("outreach_no_reply", 1, "fired")
    # It went through outreach: a stored outbound message, kind outreach, sent.
    (message,) = nudge_messages(admin_engine, w.owner)
    assert message["status"] == "sent" and message["kind"] == "outreach"
    assert message["job_id"] is not None and message["sent_by_user_id"] is not None


def test_the_nudge_is_labelled_in_the_thread_and_logged_in_the_timeline(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine)
    run(w.owner, clock, 25 * H)
    (message,) = nudge_messages(admin_engine, w.owner)

    threads = client.get(f"{API}/candidates/{w.candidate_id}/threads", headers=w.owner.headers)
    thread_id = threads.json()[0]["id"]
    detail = client.get(f"{API}/inbox/threads/{thread_id}", headers=w.owner.headers).json()
    labels = {m["id"]: m["nudge"] for m in detail["messages"]}
    assert labels[str(message["id"])] == "outreach_no_reply"
    assert [v for v in labels.values() if v is None] != []  # the first message isn't a nudge

    fired = client.get(
        f"{API}/candidates/{w.candidate_id}/activity", headers=w.owner.headers
    ).json()["items"]
    entry = next(a for a in fired if a["action"] == "nudge.fired")
    assert entry["actor_type"] == "system"
    assert entry["metadata"]["trigger"] == "outreach_no_reply"
    assert entry["metadata"]["message_id"] == str(message["id"])
    job_timeline = client.get(f"{API}/jobs/{w.job['id']}/activity", headers=w.owner.headers).json()[
        "items"
    ]
    assert "nudge.fired" in [a["action"] for a in job_timeline]
    # The message itself was queued by the system, not attributed to the recruiter.
    queued = [
        r
        for r in rows(
            admin_engine,
            "SELECT actor_type, entity_id FROM activities"
            " WHERE agency_id = :a AND action = 'outreach_message.queued'",
            a=w.owner.agency_id,
        )
        if str(r["entity_id"]) == str(message["id"])
    ]
    assert [q["actor_type"] for q in queued] == ["system"]


def test_nudges_are_spaced_and_stop_at_the_repeat_limit(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    assert run(w.owner, clock, 25 * H) == {"fired": 1}
    assert not run(w.owner, clock, 10 * H)  # 24 hours apart, not before
    assert run(w.owner, clock, 15 * H) == {"fired": 1}
    assert len(sent.sms) == 3
    run(w.owner, clock, 100 * H)  # two nudges is the default limit (this run flags ghosting)
    assert len(sent.sms) == 3
    nudged = [s for s in steps(admin_engine, w.owner) if s["trigger"] == "outreach_no_reply"]
    assert [s["step"] for s in nudged] == [1, 2]


def test_running_the_beat_twice_sends_once(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    clock.now += 25 * H
    first, second = run(w.owner, clock), run(w.owner, clock)
    assert first == {"fired": 1} and not second
    assert len(sent.sms) == 2 and len(steps(admin_engine, w.owner)) == 1


def test_a_second_worker_losing_the_race_sends_nothing(
    client, sent, clock, admin_engine, monkeypatch
):
    """Two beats that both read the subject as due: the unique key lets one step in."""
    w = world(client, admin_engine)
    clock.now += 25 * H
    agency = uuid.UUID(w.owner.agency_id)

    def due_rule_and_subjects():
        with tenant_session(agency) as db:
            rule = db.scalar(
                select(NudgeRule).where(NudgeRule.trigger == Trigger.OUTREACH_NO_REPLY)
            )
            return rule, discovery.outreach_no_reply(db, rule, clock.now)

    rule, stale = due_rule_and_subjects()  # what the slower beat read
    assert len(stale) == 1
    assert run(w.owner, clock) == {"fired": 1}  # the faster beat does the step
    monkeypatch.setattr(engine, "_steps_of", lambda db, rule, ids: {})  # it saw no steps yet
    with tenant_session(agency) as db:
        late = engine._run_messages(db, rule, stale, clock.now)
        db.rollback()
    assert not late
    assert len(sent.sms) == 2 and len(steps(admin_engine, w.owner)) == 1
    assert len(nudge_messages(admin_engine, w.owner)) == 1
    assert len(messages(admin_engine, w.owner.agency_id)) == 2


def test_a_reply_before_the_first_nudge_means_no_nudge(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    clock.now += 5 * H
    reply(client, w, "Who is this?")
    assert not run(w.owner, clock, 30 * H)
    assert len(sent.sms) == 1


def test_a_reply_stops_the_sequence_and_is_logged(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    run(w.owner, clock, 25 * H)
    assert len(sent.sms) == 2
    clock.now += H
    reply(client, w, "Thanks, I'll look at it tonight")
    assert not run(w.owner, clock, 60 * H)
    assert len(sent.sms) == 2
    stop = [s for s in steps(admin_engine, w.owner) if s["status"] == "cancelled"]
    assert [(s["step"], s["reason"]) for s in stop] == [(2, "replied")]
    assert "nudge.cancelled" in actions(admin_engine, w.owner.agency_id)


def test_a_nudge_waiting_for_quiet_hours_is_held_and_released(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    # 03:00 UTC is evening in every US zone: outside the 8 am to 8 pm window.
    clock.now = (clock.now + timedelta(days=2)).replace(hour=3)
    assert run(w.owner, clock) == {"fired": 1}
    assert len(sent.sms) == 1  # nothing went out at night
    (message,) = nudge_messages(admin_engine, w.owner)
    assert message["status"] == "scheduled" and message["send_after"] > clock.now
    (step,) = steps(admin_engine, w.owner)
    assert step["reason"] == "held_for_quiet_hours"

    clock.now = message["send_after"] + timedelta(minutes=1)
    assert delivery.dispatch_due(clock.now) == 1
    assert len(sent.sms) == 2 and sent.sms[1].to == w.phone
    assert nudge_messages(admin_engine, w.owner)[0]["status"] == "sent"


def test_a_reply_while_a_nudge_is_held_calls_it_back(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    clock.now = (clock.now + timedelta(days=2)).replace(hour=3)
    run(w.owner, clock)
    (message,) = nudge_messages(admin_engine, w.owner)
    assert message["status"] == "scheduled"

    reply(client, w, "Who is this?")
    (message,) = nudge_messages(admin_engine, w.owner)
    assert message["status"] == "failed" and message["error"].startswith("Cancelled")
    (step,) = steps(admin_engine, w.owner)
    assert (step["status"], step["reason"]) == ("cancelled", "replied")

    clock.now = clock.now + timedelta(hours=14)
    delivery.dispatch_due(clock.now)
    assert len(sent.sms) == 1  # the nudge never went out


def test_an_opt_out_ends_the_sequence(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    clock.now += H
    reply(client, w, "STOP")
    assert not run(w.owner, clock, 30 * H)
    assert len(sent.sms) == 1


def test_a_candidate_who_cant_be_reached_is_cancelled_not_nudged(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET sms_opt_in = false, email_opt_out = true WHERE id = :id",
        id=w.candidate_id,
    )
    assert run(w.owner, clock, 25 * H) == {"cancelled": 1}
    assert len(sent.sms) == 1 and not sent.email
    (step,) = steps(admin_engine, w.owner)
    assert (step["status"], step["reason"]) == ("cancelled", "no_consent")
    assert not run(w.owner, clock, 60 * H)  # and it stays cancelled


def test_a_suppressed_number_is_not_texted_by_a_nudge(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    execute_as_owner(
        admin_engine,
        "INSERT INTO contact_suppressions (id, agency_id, channel, address, reason)"
        " VALUES (gen_random_uuid(), :a, 'sms', :p, 'stop')",
        a=w.owner.agency_id,
        p=w.phone,
    )
    execute_as_owner(
        admin_engine, "UPDATE candidates SET email_opt_out = true WHERE id = :id", id=w.candidate_id
    )
    run(w.owner, clock, 25 * H)
    assert len(sent.sms) == 1
    assert steps(admin_engine, w.owner)[0]["status"] == "cancelled"


def test_the_daily_and_weekly_limits_apply_to_nudges(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    response = client.patch(
        f"{API}/outreach/settings",
        json={"daily_limit": 1, "weekly_limit": 1},
        headers=w.owner.headers,
    )
    assert response.status_code == 200, response.text
    assert run(w.owner, clock, 25 * H) == {"skipped": 1}
    assert len(sent.sms) == 1
    (step,) = steps(admin_engine, w.owner)
    assert (step["status"], step["reason"]) == ("skipped", "limit_reached")


def test_a_closed_job_stops_the_sequence(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    run(w.owner, clock, 25 * H)
    assert len(sent.sms) == 2
    response = client.patch(
        f"{API}/jobs/{w.job['id']}", json={"status": "filled"}, headers=w.owner.headers
    )
    assert response.status_code == 200, response.text
    assert run(w.owner, clock, 30 * H) == {"cancelled": 1}
    assert len(sent.sms) == 2
    assert [(s["status"], s["reason"]) for s in steps(admin_engine, w.owner)][-1] == (
        "cancelled",
        "job_closed",
    )


def test_a_rejected_candidate_is_not_nudged(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    execute_as_owner(
        admin_engine,
        "UPDATE matches SET status = 'rejected', rejection_reason = 'other' WHERE job_id = :j",
        j=w.job["id"],
    )
    assert run(w.owner, clock, 25 * H) == {"cancelled": 1}
    assert len(sent.sms) == 1


def test_a_disabled_rule_does_nothing_and_a_rule_never_reaches_back(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine)
    set_rule(client, w.owner, "outreach_no_reply", enabled=False)
    assert not run(w.owner, clock, 30 * H)
    assert len(sent.sms) == 1
    # Switching it on again counts from now: the message sent 30 hours ago isn't nudged.
    set_rule(client, w.owner, "outreach_no_reply", enabled=True)
    assert not run(w.owner, clock)
    assert len(sent.sms) == 1


def test_a_changed_delay_applies_to_the_next_run(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    set_rule(client, w.owner, "outreach_no_reply", delay_hours=48)
    assert not run(w.owner, clock, 30 * H)
    assert run(w.owner, clock, 20 * H) == {"fired": 1}


def test_a_nudge_uses_the_rules_template(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    set_rule(
        client,
        w.owner,
        "outreach_no_reply",
        body="{{first_name}}, still interested in {{job_title}}?",
    )
    run(w.owner, clock, 25 * H)
    assert sent.sms[1].body == "Casey0, still interested in Senior Java Developer?"


def test_ghosting_risk_flags_a_candidate_who_ignored_the_nudges(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    run(w.owner, clock, 25 * H)
    run(w.owner, clock, 25 * H)
    assert len(sent.sms) == 3
    assert not tasks(admin_engine, w.owner)
    assert run(w.owner, clock, 25 * H) == {"fired": 1}  # 24 hours after the second nudge
    (flag,) = tasks(admin_engine, w.owner)
    assert flag["kind"] == "ghosting_risk" and flag["status"] == "open"
    assert str(flag["candidate_id"]) == w.candidate_id and str(flag["job_id"]) == w.job["id"]
    assert "No reply after 2 nudges" in flag["reason"]
    assert not run(w.owner, clock, 100 * H)  # once
    assert len(tasks(admin_engine, w.owner)) == 1

    # The flag, with its reason, is on the candidate's match.
    def match_flag():
        found = client.get(f"{API}/jobs/{w.job['id']}/matches", headers=w.owner.headers).json()
        return next(m for m in found["items"] if m["candidate"]["id"] == w.candidate_id)[
            "ghosting_risk"
        ]

    assert match_flag() == flag["reason"]
    timeline = client.get(
        f"{API}/candidates/{w.candidate_id}/activity", headers=w.owner.headers
    ).json()["items"]
    created = next(a for a in timeline if a["action"] == "follow_up.created")
    assert created["metadata"]["reason"] == flag["reason"]

    # A late reply closes the flag.
    reply(client, w, "Sorry, been traveling! Still interested")
    (flag,) = tasks(admin_engine, w.owner)
    assert (flag["status"], flag["resolution"]) == ("done", "replied")
    assert match_flag() is None


def test_ghosting_needs_the_configured_number_of_nudges(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    set_rule(client, w.owner, "outreach_no_reply", max_repeats=1)
    run(w.owner, clock, 25 * H)
    run(w.owner, clock, 100 * H)
    assert len(sent.sms) == 2 and not tasks(admin_engine, w.owner)  # one nudge isn't "multiple"
    set_rule(client, w.owner, "ghosting_risk", max_repeats=1)
    assert run(w.owner, clock) == {"fired": 1}
    assert len(tasks(admin_engine, w.owner)) == 1
