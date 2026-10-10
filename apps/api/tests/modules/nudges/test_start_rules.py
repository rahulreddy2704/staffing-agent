"""Done-when (rules 2 and 3): two days before a placement starts the candidate is asked to
confirm, and on the start day they get a check-in; each once, through outreach."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from tests.modules.nudges.helpers import (
    client_submission,
    nudge_messages,
    reply,
    run,
    set_rule,
    steps,
    world,
)
from tests.modules.outreach.helpers import rows
from tests.support import API, actions, execute_as_owner

H = timedelta(hours=1)


def nine_am(start: date) -> datetime:
    """9 am on the start date in Texas (Central), where the test candidate lives."""
    return datetime.combine(start, time(9), tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC)


def place(client, w, clock, *, days_ahead: int = 6, **placement) -> tuple[str, date]:
    sub = client_submission(w.owner, w.candidate_id, w.job["id"], clock)
    start = (clock.now + timedelta(days=days_ahead)).date()
    body = {"start_date": start.isoformat(), "bill_rate": 95, "pay_rate": 70} | placement
    response = client.post(
        f"{API}/submissions/{sub}/status",
        json={"status": "placed", "placement": body},
        headers=w.owner.headers,
    )
    assert response.status_code == 200, response.text
    return sub, start


def test_the_start_is_confirmed_two_days_before(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    execute_as_owner(admin_engine, "UPDATE matches SET status = 'applied'")  # BS5 sets it
    _, start = place(client, w, clock)
    due = nine_am(start) - timedelta(hours=48)

    clock.now = due - H
    assert not run(w.owner, clock)
    assert sent.sms == []
    clock.now = due + H
    assert run(w.owner, clock) == {"fired": 1}
    (text,) = sent.sms
    assert text.to == w.phone
    assert f"starts on {start:%A, %b} {start.day}" in text.body
    assert "Senior Java Developer" in text.body and "Casey0" in text.body
    (step,) = steps(admin_engine, w.owner)
    assert (step["trigger"], step["status"]) == ("start_confirm", "fired")
    (message,) = nudge_messages(admin_engine, w.owner)
    assert message["kind"] == "outreach" and message["status"] == "sent"
    # Tied to the job, yet sending it didn't move the match back to "contacted".
    assert str(message["job_id"]) == w.job["id"]
    assert rows(admin_engine, "SELECT status FROM matches")[0]["status"] == "applied"

    assert not run(w.owner, clock, 5 * H)  # once
    assert len(sent.sms) == 1


def test_the_start_day_check_in_goes_out_once_that_morning(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    _, start = place(client, w, clock)

    clock.now = nine_am(start) - timedelta(hours=47)
    assert run(w.owner, clock) == {"fired": 1}  # the confirmation; the check-in isn't due yet
    assert [s["trigger"] for s in steps(admin_engine, w.owner)] == ["start_confirm"]
    clock.now = nine_am(start) + H
    assert run(w.owner, clock) == {"fired": 1}
    assert run(w.owner, clock, H) == {}
    assert [s["trigger"] for s in steps(admin_engine, w.owner)] == [
        "start_confirm",
        "start_checkin",
    ]
    assert "first day" in sent.sms[-1].body
    assert len(sent.sms) == 2


def test_a_check_in_isnt_sent_a_day_late(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    _, start = place(client, w, clock)
    clock.now = nine_am(start) + timedelta(hours=30)
    assert not run(w.owner, clock)
    assert sent.sms == []


def test_a_confirmation_isnt_sent_once_the_job_has_started(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    _, start = place(client, w, clock)
    clock.now = nine_am(start) + H
    run(w.owner, clock)
    assert [s["trigger"] for s in steps(admin_engine, w.owner)] == ["start_checkin"]


def test_a_reply_to_the_confirmation_stops_its_repeats_but_not_the_check_in(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine, contacted=False)
    set_rule(client, w.owner, "start_confirm", max_repeats=2)
    _, start = place(client, w, clock)
    clock.now = nine_am(start) - timedelta(hours=47)
    run(w.owner, clock)
    reply(client, w, "Yes, confirmed")
    assert len(sent.sms) == 1  # an "interested" reading doesn't start a pre-screen: already placed
    clock.now += 25 * H
    assert not run(w.owner, clock)  # no second confirmation
    assert actions(admin_engine, w.owner.agency_id).count("nudge.cancelled") == 1
    clock.now = nine_am(start) + H
    assert run(w.owner, clock) == {"fired": 1}  # the check-in is its own question
    assert "first day" in sent.sms[-1].body


def test_an_unanswered_confirmation_repeats(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    set_rule(client, w.owner, "start_confirm", max_repeats=2, repeat_hours=6)
    _, start = place(client, w, clock)
    clock.now = nine_am(start) - timedelta(hours=47)
    run(w.owner, clock)
    assert not run(w.owner, clock, 3 * H)
    assert run(w.owner, clock, 4 * H) == {"fired": 1}  # 7 hours on: 5 pm in Texas
    assert len(sent.sms) == 2


def test_a_cancelled_placement_or_a_moved_submission_sends_nothing(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine, contacted=False)
    sub, start = place(client, w, clock)
    response = client.put(
        f"{API}/submissions/{sub}/placement",
        json={"start_date": start.isoformat(), "status": "cancelled"},
        headers=w.owner.headers,
    )
    assert response.status_code == 200, response.text
    clock.now = nine_am(start) - timedelta(hours=47)
    assert not run(w.owner, clock)
    assert sent.sms == []


def test_a_candidate_who_opted_out_isnt_texted_about_the_start(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET sms_opt_in = false, email_opt_out = true WHERE id = :id",
        id=w.candidate_id,
    )
    _, start = place(client, w, clock)
    clock.now = nine_am(start) - timedelta(hours=47)
    assert run(w.owner, clock) == {"cancelled": 1}
    assert sent.sms == [] and sent.email == []


def test_a_long_check_in_delay_still_fires(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    set_rule(client, w.owner, "start_checkin", delay_hours=60)
    _, start = place(client, w, clock)
    clock.now = nine_am(start) + timedelta(hours=61)  # two and a half days after the start
    assert run(w.owner, clock) == {"fired": 1}
    assert [s["trigger"] for s in steps(admin_engine, w.owner)] == ["start_checkin"]


def test_a_start_message_waits_for_a_missing_setting_instead_of_giving_up(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine, contacted=False)
    set_rule(client, w.owner, "start_confirm", channel="email")
    client.patch(f"{API}/outreach/settings", json={"postal_address": ""}, headers=w.owner.headers)
    _, start = place(client, w, clock)
    clock.now = nine_am(start) - timedelta(hours=47)
    assert run(w.owner, clock) == {"waiting": 1}  # email needs the postal address
    assert steps(admin_engine, w.owner) == [] and not sent.email

    client.patch(
        f"{API}/outreach/settings",
        json={"postal_address": "1 Main St, Austin TX"},
        headers=w.owner.headers,
    )
    assert run(w.owner, clock, H) == {"fired": 1}
    assert len(sent.email) == 1 and "starts on" in sent.email[0].text


def test_a_held_start_message_is_called_back_when_the_placement_is_cancelled(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine, contacted=False)
    set_rule(client, w.owner, "start_checkin", delay_hours=14)  # 11 pm Texas time: held
    sub, start = place(client, w, clock)
    clock.now = nine_am(start) + timedelta(hours=15)
    assert run(w.owner, clock) == {"fired": 1}
    (message,) = nudge_messages(admin_engine, w.owner)
    assert message["status"] == "scheduled"

    cancelled = client.put(
        f"{API}/submissions/{sub}/placement",
        json={"start_date": start.isoformat(), "status": "cancelled"},
        headers=w.owner.headers,
    )
    assert cancelled.status_code == 200, cancelled.text
    run(w.owner, clock, timedelta(minutes=5))
    (message,) = nudge_messages(admin_engine, w.owner)
    assert message["status"] == "failed" and "placement ended" in message["error"]
    assert [s["status"] for s in steps(admin_engine, w.owner)] == ["cancelled"]


def test_the_start_rules_can_be_switched_off(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    set_rule(client, w.owner, "start_confirm", enabled=False)
    set_rule(client, w.owner, "start_checkin", enabled=False)
    _, start = place(client, w, clock)
    clock.now = nine_am(start) - timedelta(hours=47)
    assert not run(w.owner, clock)
    clock.now = nine_am(start) + H
    assert not run(w.owner, clock)
    assert sent.sms == []
