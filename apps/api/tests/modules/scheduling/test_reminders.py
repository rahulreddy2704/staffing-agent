"""Reminders (24 hours and 1 hour before) and the dispatcher: idempotent, skipped when they would be
noise, held by quiet hours, stopped by a STOP, and a lost task picked up again."""

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.tenancy import tenant_session
from app.modules.outreach import delivery
from app.modules.scheduling import calendar_sync
from app.modules.scheduling.models import Interview
from app.modules.scheduling.tasks import process_interview
from tests.modules.outreach.helpers import messages, text_in
from tests.modules.scheduling.flows import book_first, interview_row, recruiter_call
from tests.modules.scheduling.helpers import at, clock_text, notices, rows, texas_at
from tests.support import API, actions, execute_as_owner


def owner_agency(owner):
    return uuid.UUID(owner.agency_id)


def interview_uuid(value):
    return uuid.UUID(value)


def kinds(admin_engine, agency_id, audience=None):
    return sorted(
        n["kind"]
        for n in notices(admin_engine, agency_id)
        if n["kind"].startswith("reminder") and audience in (None, n["audience"])
    )


def texts(sent, phone):
    return [m.body for m in sent.sms_to(phone)]


def test_booked_with_more_than_a_day_to_go_gets_both_reminders_exactly_once(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    start = at(scheduling_clock, 3)
    made = book_first(client, owner, sent, admin_engine, [start])
    base = len(texts(sent, made.phone))

    for moment in (
        start - timedelta(hours=24, minutes=1),  # a minute too early
        start - timedelta(hours=24),
        start - timedelta(hours=23),
        start - timedelta(hours=2),
        start - timedelta(hours=1),
        start - timedelta(minutes=30),
        start + timedelta(minutes=1),  # started: nothing more
    ):
        scheduling_clock.now = moment
        calendar_sync.dispatch()
        calendar_sync.dispatch()

    assert kinds(admin_engine, owner.agency_id, "candidate") == ["reminder_1h", "reminder_24h"]
    assert kinds(admin_engine, owner.agency_id, "recruiter") == ["reminder_1h", "reminder_24h"]
    assert kinds(admin_engine, owner.agency_id, "client") == ["reminder_1h", "reminder_24h"]
    assert len(texts(sent, made.phone)) == base + 2


def test_reminder_text_gives_the_time_in_the_interviews_zone_and_the_link(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    start = at(scheduling_clock, 3)  # 16:00 UTC: 10:00 am CST or 11:00 am CDT, by the date
    made = book_first(client, owner, sent, admin_engine, [start])
    scheduling_clock.now = start - timedelta(hours=24)

    calendar_sync.dispatch()

    reminder = texts(sent, made.phone)[-1]
    assert reminder.startswith("Reminder: your video interview for the Senior Java Developer role")
    local = start.astimezone(ZoneInfo("America/Chicago"))  # the day follows the test clock
    assert f"{local:%a %b} {local.day}, {clock_text(start)}" in reminder
    assert "Join: https://meet.example.com/abc" in reminder
    assert f"/i/{made.token}" in reminder
    last = messages(admin_engine, owner.agency_id)[-1]
    assert last["kind"] == "service" and last["status"] == "sent"


def test_the_recruiter_and_client_get_reminder_emails(
    client, owner, sent, calendar, mail, scheduling_clock, admin_engine
):
    start = at(scheduling_clock, 3)
    made = book_first(client, owner, sent, admin_engine, [start])
    scheduling_clock.now = start - timedelta(hours=1)

    calendar_sync.dispatch()

    reminders = [m for m in mail if m.subject.startswith("Interview in about an hour")]
    assert sorted(m.to for m in reminders) == sorted([owner.email, made.sent.client_email])
    assert "Ravi Kumar" in reminders[0].subject and clock_text(start) in reminders[0].subject
    assert "Reminder: the video interview with Ravi Kumar" in reminders[0].text
    assert all(not m.attachments for m in reminders)


def test_a_reminder_for_a_time_confirmed_after_its_moment_is_not_sent(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    start = at(scheduling_clock, 1)  # booked 23 hours ahead: the 24-hour reminder never applies
    made = book_first(client, owner, sent, admin_engine, [start])
    base = len(texts(sent, made.phone))

    scheduling_clock.now = start - timedelta(hours=23)
    calendar_sync.dispatch()
    scheduling_clock.now = start - timedelta(hours=1)
    calendar_sync.dispatch()

    assert kinds(admin_engine, owner.agency_id, "candidate") == ["reminder_1h"]
    assert len(texts(sent, made.phone)) == base + 1


def test_a_late_dispatcher_skips_the_day_reminder_when_under_three_hours_remain(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    start = at(scheduling_clock, 3)
    book_first(client, owner, sent, admin_engine, [start])

    scheduling_clock.now = start - timedelta(hours=2, minutes=30)  # the beat was down all day
    calendar_sync.dispatch()
    assert kinds(admin_engine, owner.agency_id) == []
    scheduling_clock.now = start - timedelta(minutes=50)
    calendar_sync.dispatch()

    assert set(kinds(admin_engine, owner.agency_id)) == {"reminder_1h"}


def test_a_reschedule_starts_the_reminders_over_for_the_new_time(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    first, second = at(scheduling_clock, 3), at(scheduling_clock, 6)
    made = book_first(client, owner, sent, admin_engine, [first])
    scheduling_clock.now = first - timedelta(hours=24)
    calendar_sync.dispatch()
    assert kinds(admin_engine, owner.agency_id, "candidate") == ["reminder_24h"]

    recruiter_call(client, owner, made.interview_id, "reschedule", starts_at=second.isoformat())
    scheduling_clock.now = second - timedelta(hours=24)
    calendar_sync.dispatch()
    calendar_sync.dispatch()

    sequences = sorted(
        (n["sequence"], n["kind"])
        for n in notices(admin_engine, owner.agency_id)
        if n["kind"] == "reminder_24h" and n["audience"] == "candidate"
    )
    assert sequences == [(0, "reminder_24h"), (1, "reminder_24h")]  # once per version of the time


def test_reminders_follow_the_agencys_toggles(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    client.patch(
        f"{API}/scheduling/settings",
        json={"reminder_24h": False, "remind_client": False},
        headers=owner.headers,
    )
    start = at(scheduling_clock, 3)
    book_first(client, owner, sent, admin_engine, [start])

    for moment in (start - timedelta(hours=24), start - timedelta(hours=1)):
        scheduling_clock.now = moment
        calendar_sync.dispatch()

    assert kinds(admin_engine, owner.agency_id, "candidate") == ["reminder_1h"]
    assert kinds(admin_engine, owner.agency_id, "recruiter") == ["reminder_1h"]
    assert kinds(admin_engine, owner.agency_id, "client") == []


def test_an_interview_marked_done_gets_no_more_reminders(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    start = at(scheduling_clock, 3)
    made = book_first(client, owner, sent, admin_engine, [start])
    scheduling_clock.now = start - timedelta(minutes=50)
    execute_as_owner(admin_engine, "UPDATE interviews SET status = 'completed', outcome_at = now()")

    calendar_sync.dispatch()

    assert kinds(admin_engine, owner.agency_id) == []
    assert interview_row(admin_engine, owner.agency_id, made.interview_id)["status"] == "completed"


def test_a_stop_after_booking_blocks_the_candidates_reminders_but_not_the_others(
    client, owner, sent, calendar, mail, scheduling_clock, admin_engine
):
    start = at(scheduling_clock, 3)
    made = book_first(client, owner, sent, admin_engine, [start])
    text_in(client, made.phone, "STOP", sid="SM-stop-reminder")
    base = len(texts(sent, made.phone))
    scheduling_clock.now = start - timedelta(hours=24)

    calendar_sync.dispatch()

    (blocked,) = [
        n
        for n in notices(admin_engine, owner.agency_id)
        if n["kind"] == "reminder_24h" and n["audience"] == "candidate"
    ]
    assert blocked["status"] == "blocked" and blocked["detail"] == "opted_out"
    assert blocked["outreach_message_id"] is None
    assert len(texts(sent, made.phone)) == base  # no text, and no email around the STOP
    assert len(sent.email) == 0
    assert [m for m in mail if m.to == owner.email and "tomorrow" in m.subject]


def test_a_text_reminder_in_quiet_hours_waits_for_the_morning(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    # 7:30 am in Texas: the 24-hour reminder is due at 7:30 am the day before, which
    # is quiet hours, so the text is held until the morning window opens.
    start = texas_at(scheduling_clock, 3, 7, 30)
    made = book_first(client, owner, sent, admin_engine, [start])
    base = len(texts(sent, made.phone))

    scheduling_clock.now = start - timedelta(hours=24)
    calendar_sync.dispatch()

    held = [m for m in messages(admin_engine, owner.agency_id) if m["kind"] == "service"][-1]
    assert held["status"] == "scheduled" and len(texts(sent, made.phone)) == base
    scheduling_clock.now = start - timedelta(hours=22)  # 9:30 am the day before
    delivery.dispatch_due()
    assert len(texts(sent, made.phone)) == base + 1
    assert texts(sent, made.phone)[-1].startswith("Reminder: your video interview")


def test_a_one_hour_reminder_that_quiet_hours_would_hold_past_the_start_goes_by_email(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    start = texas_at(scheduling_clock, 3, 7, 30)  # the 1-hour reminder is 6:30 am
    made = book_first(client, owner, sent, admin_engine, [start])
    base = len(texts(sent, made.phone))

    scheduling_clock.now = start - timedelta(hours=1)
    calendar_sync.dispatch()

    (reminder,) = [
        n
        for n in notices(admin_engine, owner.agency_id)
        if n["kind"] == "reminder_1h" and n["audience"] == "candidate"
    ]
    assert (reminder["status"], reminder["channel"]) == (
        "sent",
        "email",
    )  # email has no quiet hours
    assert len(texts(sent, made.phone)) == base and sent.email[-1].subject.startswith(
        "Starting soon"
    )


def test_that_reminder_is_skipped_when_the_candidate_can_only_be_texted(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    start = texas_at(scheduling_clock, 3, 7, 30)
    made = book_first(client, owner, sent, admin_engine, [start], email_opt_out=True)
    base = len(texts(sent, made.phone))

    scheduling_clock.now = start - timedelta(hours=1)
    calendar_sync.dispatch()

    (reminder,) = [
        n
        for n in notices(admin_engine, owner.agency_id)
        if n["kind"] == "reminder_1h" and n["audience"] == "candidate"
    ]
    assert (reminder["status"], reminder["detail"]) == ("skipped", "quiet_hours")
    assert len(texts(sent, made.phone)) == base
    assert kinds(admin_engine, owner.agency_id, "recruiter") == ["reminder_1h"]


# --- the dispatcher recovers lost work ------------------------------------


def test_a_lost_task_is_picked_up_by_the_dispatcher(
    client, owner, sent, calendar, scheduling_clock, admin_engine, monkeypatch
):
    monkeypatch.setattr(calendar_sync, "enqueue", lambda *args: None)  # the broker lost the task
    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])
    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert row["calendar_synced_sequence"] is None and calendar.calls == []

    scheduling_clock.now = datetime.now(UTC) + timedelta(minutes=5)
    handled = calendar_sync.dispatch()

    assert handled == 1 and calendar.kinds() == ["create"]
    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert row["calendar_synced_sequence"] == 0 and row["calendar_event_id"] == "evt-1"
    calendar_sync.dispatch()
    assert calendar.kinds() == ["create"]  # done once; a second run finds nothing owed


def test_processing_an_interview_twice_does_not_duplicate_the_event_or_the_emails(
    client, owner, sent, calendar, mail, scheduling_clock, admin_engine
):
    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])
    emails = len(mail)

    calendar_sync.process(owner_agency(owner), interview_uuid(made.interview_id))
    calendar_sync.process(owner_agency(owner), interview_uuid(made.interview_id))

    assert calendar.kinds() == ["create"] and len(mail) == emails


def test_a_locked_interview_is_left_to_whoever_holds_it(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])
    execute_as_owner(admin_engine, "UPDATE interviews SET calendar_synced_sequence = NULL")
    with tenant_session(owner_agency(owner)) as db:
        db.scalar(
            select(Interview)
            .where(Interview.id == interview_uuid(made.interview_id))
            .with_for_update()
        )
        calendar_sync.process(owner_agency(owner), interview_uuid(made.interview_id))  # skipped
        assert calendar.kinds() == ["create"]  # nothing new: another worker has the row

    calendar_sync.process(owner_agency(owner), interview_uuid(made.interview_id))
    assert calendar.kinds() == ["create", "update"]


def test_agencies_with_recruitment_off_get_no_calendar_work_or_reminders(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    start = at(scheduling_clock, 3)
    made = book_first(client, owner, sent, admin_engine, [start])
    base = len(texts(sent, made.phone))
    execute_as_owner(
        admin_engine,
        "UPDATE agencies SET settings = settings || '{\"recruitment_enabled\": false}'::jsonb",
    )
    scheduling_clock.now = start - timedelta(hours=24)

    assert calendar_sync.dispatch() == 0  # the lookup skips the agency
    process_interview(owner.agency_id, made.interview_id)  # and so does the task itself

    assert kinds(admin_engine, owner.agency_id) == [] and len(texts(sent, made.phone)) == base
    execute_as_owner(
        admin_engine,
        "UPDATE agencies SET settings = settings || '{\"recruitment_enabled\": true}'::jsonb",
    )
    assert calendar_sync.dispatch() == 1  # they catch up when it is switched back on
    assert set(kinds(admin_engine, owner.agency_id)) == {"reminder_24h"}
    assert rows(
        admin_engine, "SELECT count(*) AS n FROM interview_notices WHERE status = 'queued'"
    ) == [{"n": 0}]
    assert "interview.notice_sent" in actions(admin_engine, owner.agency_id)
