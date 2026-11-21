"""Reschedule, cancel and no-show: by the candidate from the link (within the cutoff) and by the
recruiter in the UI. Calendar events follow, client times are re-offered, stats count outcomes."""

from datetime import timedelta

from tests.modules.scheduling.flows import (
    book_first,
    book_for,
    interview_row,
    recruiter_call,
)
from tests.modules.scheduling.helpers import (
    at,
    create_offer,
    interviews,
    link_token,
    notices,
    page,
    pick,
    rows,
    sent_submittal,
)
from tests.support import API, actions


def two_times(clock):
    return [at(clock, 3), at(clock, 4)]


def texts(sent, phone):
    return [m.body for m in sent.sms_to(phone)]


# --- the candidate reschedules ------------------------------------


def test_a_candidate_moves_to_another_of_the_offered_times(
    client, owner, sent, calendar, mail, scheduling_clock, admin_engine
):
    times = two_times(scheduling_clock)
    made = book_first(client, owner, sent, admin_engine, times, which=0)
    before = len(texts(sent, made.phone))

    view = pick(client, made.token, "reschedule", slot_id=made.slot_ids[1])

    assert view["booking"]["starts_at"].startswith(times[1].strftime("%Y-%m-%dT%H:%M"))
    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert row["starts_at"] == times[1] and row["sequence"] == 1 and row["status"] == "scheduled"
    # The first time is free again; the second is taken.
    states = rows(admin_engine, "SELECT status FROM interview_slots ORDER BY starts_at")
    assert [s["status"] for s in states] == ["open", "taken"]
    # The calendar event was updated (same UID, higher SEQUENCE) and the client's invite with it.
    assert calendar.kinds() == ["create", "update"]
    update = calendar.calls[1][2]
    assert update.uid == row["uid"] and update.sequence == 1 and update.starts_at == times[1]
    # The candidate got the new time through outreach; the recruiter got a heads-up email.
    assert texts(sent, made.phone)[before].startswith("Updated: your video interview")
    assert [m.subject for m in mail if m.to == owner.email and "moved" in m.subject]
    kinds = {
        (n["kind"], n["audience"], n["sequence"]) for n in notices(admin_engine, owner.agency_id)
    }
    assert {
        ("update", "candidate", 1),
        ("update", "client", 1),
        ("alert_rescheduled", "recruiter", 1),
    } <= kinds
    assert "interview.rescheduled" in actions(admin_engine, owner.agency_id)


def test_moving_to_the_time_they_already_have_is_refused(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    made = book_first(client, owner, sent, admin_engine, two_times(scheduling_clock))

    refused = pick(client, made.token, "reschedule", expect=409, slot_id=made.slot_ids[0])

    assert "already have" in refused["detail"]
    assert interview_row(admin_engine, owner.agency_id, made.interview_id)["sequence"] == 0


def test_the_cutoff_closes_changes_from_the_link_but_not_for_the_recruiter(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    times = two_times(scheduling_clock)
    made = book_first(client, owner, sent, admin_engine, times)
    scheduling_clock.now = times[0] - timedelta(hours=23)  # the default cutoff is 24 hours

    late = pick(client, made.token, "reschedule", expect=409, slot_id=made.slot_ids[1])
    gone = pick(client, made.token, "cancel", expect=409)

    assert "close 24 hours before" in late["detail"] and "contact your recruiter" in late["detail"]
    assert "close 24 hours before" in gone["detail"]
    view = page(client, made.token)
    assert view["booking"]["can_change"] is False and view["booking"]["starts_at"]
    assert interview_row(admin_engine, owner.agency_id, made.interview_id)["status"] == "scheduled"
    # The recruiter can still cancel it.
    recruiter_call(client, owner, made.interview_id, "cancel", reason="Client moved it")


def test_the_cutoff_is_an_agency_setting(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    times = two_times(scheduling_clock)
    made = book_first(client, owner, sent, admin_engine, times)
    scheduling_clock.now = times[0] - timedelta(hours=23)
    pick(client, made.token, "cancel", expect=409)

    client.patch(
        f"{API}/scheduling/settings", json={"candidate_cutoff_hours": 12}, headers=owner.headers
    )

    view = pick(client, made.token, "reschedule", slot_id=made.slot_ids[1])
    assert view["cutoff_hours"] == 12 and view["status"] == "booked"


# --- the candidate cancels ------------------------------------


def test_a_candidate_cancels_from_the_link_and_the_time_goes_back_on_the_offer(
    client, owner, sent, calendar, mail, scheduling_clock, admin_engine
):
    times = two_times(scheduling_clock)
    made = book_first(client, owner, sent, admin_engine, times)
    before = len(texts(sent, made.phone))

    view = pick(client, made.token, "cancel", reason="I took another job")

    assert view["status"] == "open" and view["booking"] is None
    assert len(view["slots"]) == 2  # both times can be picked again (client times re-offered)
    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert row["status"] == "cancelled" and row["cancelled_by"] == "candidate"
    assert row["cancel_reason"] == "I took another job" and row["sequence"] == 1
    assert [s["status"] for s in rows(admin_engine, "SELECT status FROM interview_slots")] == [
        "open",
        "open",
    ]
    assert rows(admin_engine, "SELECT status FROM interview_offers") == [{"status": "open"}]
    # The calendar event is cancelled with a SEQUENCE above the request's, and the candidate and
    # the recruiter are told.
    assert calendar.kinds() == ["create", "cancel"] and calendar.events == {}
    assert calendar.calls[1][2].sequence == 1
    assert texts(sent, made.phone)[before].startswith("Cancelled: your video interview")
    assert [m for m in mail if m.to == owner.email and "cancelled" in m.subject]
    # The submission stays at `interview` (BS6's corrections are the recruiter's call).
    assert rows(admin_engine, "SELECT status FROM submissions") == [{"status": "interview"}]
    # They can pick again from the same link.
    again = pick(client, made.token, "book", slot_id=made.slot_ids[0])
    assert again["status"] == "booked"
    assert [i["status"] for i in interviews(admin_engine, owner.agency_id)] == [
        "cancelled",
        "scheduled",
    ]


def test_a_cancelled_interview_has_no_reminders(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    from app.modules.scheduling import calendar_sync

    times = two_times(scheduling_clock)
    made = book_first(client, owner, sent, admin_engine, times)
    pick(client, made.token, "cancel")
    sent_before = len(texts(sent, made.phone))

    scheduling_clock.now = times[0] - timedelta(hours=1)
    calendar_sync.dispatch()

    assert len(texts(sent, made.phone)) == sent_before
    kinds = [n["kind"] for n in notices(admin_engine, owner.agency_id)]
    assert "reminder_24h" not in kinds and "reminder_1h" not in kinds


# --- the recruiter ------------------------------------


def test_a_recruiter_sets_a_new_time_agreed_with_the_client(
    client, owner, sent, calendar, mail, scheduling_clock, admin_engine
):
    times = two_times(scheduling_clock)
    made = book_first(client, owner, sent, admin_engine, times)
    before = len(texts(sent, made.phone))
    new_local = (scheduling_clock.now + timedelta(days=6)).replace(hour=15, minute=30, tzinfo=None)

    detail = recruiter_call(
        client,
        owner,
        made.interview_id,
        "reschedule",
        starts_at=new_local.isoformat(),
        timezone="America/Chicago",
        duration_minutes=45,
        meeting_link="https://meet.example.com/new",
    )

    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert row["sequence"] == 1 and row["slot_id"] is None
    assert row["starts_at"].hour in (20, 21) and row["ends_at"] - row["starts_at"] == timedelta(
        minutes=45
    )
    assert (
        row["meeting_link"] == "https://meet.example.com/new"
        and row["timezone"] == "America/Chicago"
    )
    assert detail["sequence"] == 1 and detail["calendar_synced"] is True
    # The old slot is open again; the calendar and the candidate follow; the recruiter who made
    # the change gets no heads-up about their own action.
    assert [s["status"] for s in rows(admin_engine, "SELECT status FROM interview_slots")] == [
        "open",
        "open",
    ]
    assert calendar.kinds() == ["create", "update"]
    assert texts(sent, made.phone)[before].startswith("Updated: your video interview")
    assert not [m for m in mail if m.to == owner.email and "moved" in m.subject]
    assert {(n["kind"], n["audience"]) for n in detail["notices"]} >= {("update", "candidate")}


def test_a_recruiter_cannot_move_it_to_the_past_or_move_what_is_over(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    made = book_first(client, owner, sent, admin_engine, two_times(scheduling_clock))
    soon = (scheduling_clock.now + timedelta(minutes=20)).isoformat()

    refused = recruiter_call(client, owner, made.interview_id, "reschedule", 400, starts_at=soon)
    assert "at least an hour" in refused["detail"]
    recruiter_call(client, owner, made.interview_id, "cancel")

    again = recruiter_call(
        client,
        owner,
        made.interview_id,
        "reschedule",
        409,
        starts_at=at(scheduling_clock, 9).isoformat(),
    )
    assert "no longer scheduled" in again["detail"]
    recruiter_call(client, owner, made.interview_id, "cancel", 409)


def test_a_recruiter_cancels_and_re_offers_the_time(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    times = two_times(scheduling_clock)
    made = book_first(client, owner, sent, admin_engine, times)

    detail = recruiter_call(
        client, owner, made.interview_id, "cancel", reason="Client asked to redo"
    )

    assert detail["status"] == "cancelled" and detail["cancelled_by"] == "recruiter"
    view = page(client, made.token)
    assert view["status"] == "open" and len(view["slots"]) == 2
    assert calendar.kinds() == ["create", "cancel"]


def test_a_recruiter_cancels_and_the_client_takes_the_time_back(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    times = two_times(scheduling_clock)
    made = book_first(client, owner, sent, admin_engine, times, which=0)

    recruiter_call(
        client, owner, made.interview_id, "cancel", reason="Interviewer out", reoffer=False
    )

    states = rows(admin_engine, "SELECT status FROM interview_slots ORDER BY starts_at")
    assert [s["status"] for s in states] == ["withdrawn", "withdrawn"]  # nothing left to pick
    assert page(client, made.token)["status"] == "cancelled"
    needs = client.get(f"{API}/interviews/needs-scheduling", headers=owner.headers).json()["items"]
    assert [i["reason"] for i in needs] == ["no_times"]  # the client still wants the interview


def test_offering_new_times_after_a_cancellation_sends_a_new_link(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    made = book_first(client, owner, sent, admin_engine, two_times(scheduling_clock))
    recruiter_call(client, owner, made.interview_id, "cancel", reoffer=False)
    old_token = made.token

    create_offer(client, owner, made.sent.submission_id, [at(scheduling_clock, 8)])

    new_token = link_token(sent, made.phone)
    assert new_token != old_token
    pick(client, new_token, "book", slot_id=page(client, new_token)["slots"][0]["id"])
    assert [i["status"] for i in interviews(admin_engine, owner.agency_id)] == [
        "cancelled",
        "scheduled",
    ]


# --- outcomes and stats ------------------------------------


def test_an_outcome_can_only_be_recorded_once_the_interview_has_started(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    times = two_times(scheduling_clock)
    made = book_first(client, owner, sent, admin_engine, times)

    early = recruiter_call(client, owner, made.interview_id, "outcome", 400, outcome="completed")
    assert "once the interview has started" in early["detail"]
    scheduling_clock.now = times[0] + timedelta(minutes=5)

    detail = recruiter_call(client, owner, made.interview_id, "outcome", outcome="completed")

    assert detail["status"] == "completed" and detail["awaiting_outcome"] is False
    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert str(row["outcome_by_user_id"]) == owner.user_id and row["outcome_at"] is not None
    recruiter_call(client, owner, made.interview_id, "outcome", 409, outcome="candidate_no_show")
    recruiter_call(client, owner, made.interview_id, "cancel", 409)
    assert "interview.outcome_recorded" in actions(admin_engine, owner.agency_id)
    bogus = client.post(
        f"{API}/interviews/{made.interview_id}/outcome",
        json={"outcome": "bogus"},
        headers=owner.headers,
    )
    assert bogus.status_code == 422


def test_an_interview_whose_time_passed_waits_in_past_for_its_outcome(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    times = two_times(scheduling_clock)
    book_first(client, owner, sent, admin_engine, times)

    upcoming = client.get(f"{API}/interviews", headers=owner.headers).json()
    assert upcoming["counts"] == {"upcoming": 1, "needs_scheduling": 0, "past": 0}
    assert upcoming["items"][0]["awaiting_outcome"] is False

    scheduling_clock.now = times[0] + timedelta(hours=2)
    after = client.get(f"{API}/interviews", headers=owner.headers).json()
    past = client.get(f"{API}/interviews", params={"view": "past"}, headers=owner.headers).json()

    assert after["items"] == [] and after["counts"]["past"] == 1
    assert (
        past["items"][0]["awaiting_outcome"] is True and past["items"][0]["status"] == "scheduled"
    )


def test_no_shows_feed_the_recruiter_and_candidate_stats_and_the_ghosting_flag(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    first = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])
    # The same candidate, submitted to a second client, books again.
    second = book_for(
        client,
        owner,
        sent,
        admin_engine,
        sent_submittal(client, owner, candidate_id=first.sent.candidate_id),
        [at(scheduling_clock, 4)],
    )
    other = book_first(
        client, owner, sent, admin_engine, [at(scheduling_clock, 3, hour=18)], name="Sam Solid"
    )
    scheduling_clock.now = at(scheduling_clock, 6)

    recruiter_call(client, owner, first.interview_id, "outcome", outcome="candidate_no_show")
    listing = client.get(f"{API}/interviews", params={"view": "past"}, headers=owner.headers).json()
    flagged = {i["id"]: i["candidate_stats"] for i in listing["items"]}
    assert (
        flagged[first.interview_id]["no_shows"] == 1
        and flagged[first.interview_id]["ghosting"] is False
    )

    recruiter_call(client, owner, second.interview_id, "outcome", outcome="candidate_no_show")
    recruiter_call(client, owner, other.interview_id, "outcome", outcome="client_no_show")

    stats = client.get(f"{API}/interviews/stats", headers=owner.headers).json()
    (mine,) = stats["recruiters"]
    assert mine["recruiter"]["id"] == owner.user_id
    assert (mine["candidate_no_shows"], mine["client_no_shows"], mine["completed"]) == (2, 1, 0)
    assert [(g["candidate"]["id"], g["no_shows"]) for g in stats["ghosting"]] == [
        (first.sent.candidate_id, 2)
    ]  # two no-shows reach the flag; a client no-show is not the candidate's
    listing = client.get(f"{API}/interviews", params={"view": "past"}, headers=owner.headers).json()
    by_candidate = {i["candidate"]["id"]: i["candidate_stats"] for i in listing["items"]}
    assert by_candidate[first.sent.candidate_id] == {
        "completed": 0,
        "no_shows": 2,
        "cancelled": 0,
        "ghosting": True,
    }
    assert by_candidate[other.sent.candidate_id]["ghosting"] is False


def test_the_ghosting_threshold_is_the_agencys_setting(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])
    scheduling_clock.now = at(scheduling_clock, 4)
    recruiter_call(client, owner, made.interview_id, "outcome", outcome="candidate_no_show")
    client.patch(
        f"{API}/scheduling/settings", json={"no_show_flag_count": 1}, headers=owner.headers
    )

    stats = client.get(f"{API}/interviews/stats", headers=owner.headers).json()

    assert [g["no_shows"] for g in stats["ghosting"]] == [1]


def test_old_no_shows_age_out_of_the_flag(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])
    scheduling_clock.now = at(scheduling_clock, 4)
    recruiter_call(client, owner, made.interview_id, "outcome", outcome="candidate_no_show")
    client.patch(
        f"{API}/scheduling/settings", json={"no_show_flag_count": 1}, headers=owner.headers
    )
    assert client.get(f"{API}/interviews/stats", headers=owner.headers).json()["ghosting"]

    scheduling_clock.now += timedelta(days=200)

    assert client.get(f"{API}/interviews/stats", headers=owner.headers).json()["ghosting"] == []
