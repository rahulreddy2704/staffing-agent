"""The candidate's page: picking a time (first come, first served), double-booking races,
expiry, asking for other times, and the downloadable calendar file."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from app.core.errors import ConflictError
from app.modules.scheduling import booking
from tests.modules.scheduling.flows import book_first, book_for
from tests.modules.scheduling.helpers import (
    at,
    candidate_phone,
    create_offer,
    interviews,
    link_token,
    notices,
    page,
    pick,
    rows,
    sent_submittal,
)
from tests.modules.scheduling.test_ics_slots import unfold
from tests.support import API, actions, execute_as_owner


def test_the_public_page_shows_only_what_a_candidate_should_see(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    submitted = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, submitted.candidate_id)
    create_offer(
        client,
        owner,
        submitted.submission_id,
        [at(scheduling_clock, 3)],
        notes="Ask for Priya at the front desk",
        location="1 Main St, Dallas",
    )

    view = page(client, link_token(sent, phone))

    assert set(view) == {
        "agency_name",
        "candidate_first_name",
        "job_title",
        "status",
        "interview_type",
        "duration_minutes",
        "timezone",
        "expires_at",
        "slots",
        "booking",
        "other_times_requested",
        "cutoff_hours",
    }
    assert view["agency_name"] == "Acme Staffing" and view["booking"] is None
    assert view["timezone"] == "America/Chicago" and view["duration_minutes"] == 30
    for private in ("Priya", "front desk", "contoso", "meet.example.com", "Client of"):
        assert private not in str(view)  # nothing about the client, notes or the meeting link yet


def test_booking_shows_the_meeting_details_and_closes_the_other_times(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    times = [at(scheduling_clock, 3), at(scheduling_clock, 4)]

    made = book_first(client, owner, sent, admin_engine, times, which=1)

    view = page(client, made.token)
    assert view["status"] == "booked"
    assert [s["starts_at"][:16] for s in view["slots"]] == [  # the other time, to move to
        times[0].strftime("%Y-%m-%dT%H:%M")
    ]
    assert view["booking"]["meeting_link"] == "https://meet.example.com/abc"
    assert view["booking"]["can_change"] is True
    assert view["booking"]["can_change_until"].startswith(
        (times[1] - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M")
    )
    states = rows(admin_engine, "SELECT status FROM interview_slots ORDER BY starts_at")
    assert [s["status"] for s in states] == ["open", "taken"]
    scheduling_clock.now = times[1] - timedelta(hours=20)  # inside the 24-hour cutoff
    late = page(client, made.token)
    assert late["booking"]["can_change"] is False and late["slots"] == []
    assert {"interview_offer.booked", "interview.booked"} <= set(
        actions(admin_engine, owner.agency_id)
    )


def test_a_booked_offer_cannot_be_booked_again(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    made = book_first(
        client, owner, sent, admin_engine, [at(scheduling_clock, 3), at(scheduling_clock, 4)]
    )

    refused = pick(client, made.token, "book", expect=409, slot_id=made.slot_ids[1])

    assert "already picked" in refused["detail"]
    assert len(interviews(admin_engine, owner.agency_id)) == 1


def test_a_slot_from_another_link_or_a_made_up_id_is_refused(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    first = sent_submittal(client, owner)
    second = sent_submittal(client, owner, name="Sam Second")
    create_offer(client, owner, first.submission_id, [at(scheduling_clock, 3)])
    other = create_offer(client, owner, second.submission_id, [at(scheduling_clock, 3)])
    token = link_token(sent, candidate_phone(admin_engine, first.candidate_id))

    pick(client, token, "book", expect=404, slot_id=other["slots"][0]["id"])
    pick(client, token, "book", expect=404, slot_id=str(uuid.uuid4()))
    pick(client, token, "book", expect=422, slot_id="not-an-id")

    assert interviews(admin_engine, owner.agency_id) == []


def test_bad_tokens_are_a_404_with_no_detail_about_which_part_was_wrong(client, owner):
    for token in ("x", "0" * 32, "G" * 32, "0" * 31, "' OR 1=1 --"):
        for method, suffix in (("GET", ""), ("POST", "/book"), ("GET", "/calendar.ics")):
            response = client.request(
                method, f"{API}/schedule/{token}{suffix}", json=None if method == "GET" else {}
            )
            assert response.status_code in (404, 422), (token, suffix, response.status_code)
        assert client.get(f"{API}/schedule/{token}").json() == {"detail": "This link isn't valid."}


def test_a_time_too_close_to_now_is_not_offered_and_cannot_be_picked(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    submitted = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, submitted.candidate_id)
    offer = create_offer(
        client, owner, submitted.submission_id, [at(scheduling_clock, 1), at(scheduling_clock, 3)]
    )
    token = link_token(sent, phone)
    assert len(page(client, token)["slots"]) == 2

    scheduling_clock.now = at(scheduling_clock, 1) - timedelta(
        minutes=30
    )  # the first is 30 min away

    assert [s["id"] for s in page(client, token)["slots"]] == [offer["slots"][1]["id"]]
    refused = pick(client, token, "book", expect=409, slot_id=offer["slots"][0]["id"])
    assert "just taken" in refused["detail"]


# --- races ------------------------------------


def _race(token_slots: list[tuple[str, str]]) -> list[str | ConflictError]:
    """Each (token, slot) tries to book at the same moment."""
    barrier = threading.Barrier(len(token_slots))

    def attempt(args: tuple[str, str]):
        barrier.wait()
        try:
            booking.book(args[0], uuid.UUID(args[1]))
            return "booked"
        except ConflictError as exc:
            return exc

    with ThreadPoolExecutor(len(token_slots)) as pool:
        return list(pool.map(attempt, token_slots))


def test_two_candidates_cannot_take_the_same_client_time(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    first = sent_submittal(client, owner)
    job = {"id": first.job_id}
    second = sent_submittal(client, owner, name="Sam Second", job=job)
    shared = at(scheduling_clock, 3)  # the client offered one time for both candidates
    other_time = at(scheduling_clock, 4)
    offer_a = create_offer(client, owner, first.submission_id, [shared, other_time])
    offer_b = create_offer(client, owner, second.submission_id, [shared])
    token_a = link_token(sent, candidate_phone(admin_engine, first.candidate_id))
    token_b = link_token(sent, candidate_phone(admin_engine, second.candidate_id))

    results = _race([(token_a, offer_a["slots"][0]["id"]), (token_b, offer_b["slots"][0]["id"])])

    assert sorted(r if r == "booked" else "lost" for r in results) == ["booked", "lost"]
    loser = next(r for r in results if r != "booked")
    assert "just taken" in loser.message
    taken = rows(admin_engine, "SELECT count(*) AS n FROM interview_slots WHERE status = 'taken'")
    assert taken == [{"n": 1}]
    (interview,) = interviews(admin_engine, owner.agency_id)
    assert interview["starts_at"] == shared
    # The loser sees the time gone, still has their other choices, and the winner is untouched.
    loser_token = token_b if str(interview["candidate_id"]) == first.candidate_id else token_a
    view = page(client, loser_token)
    assert view["status"] == "open"
    assert shared.isoformat()[:16] not in str([s["starts_at"] for s in view["slots"]])
    assert interview["status"] == "scheduled"


def test_one_candidate_double_clicking_or_using_two_tabs_books_exactly_once(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    submitted = sent_submittal(client, owner)
    offer = create_offer(
        client, owner, submitted.submission_id, [at(scheduling_clock, 3), at(scheduling_clock, 4)]
    )
    token = link_token(sent, candidate_phone(admin_engine, submitted.candidate_id))
    first, second = offer["slots"][0]["id"], offer["slots"][1]["id"]

    same = _race([(token, first), (token, first)])
    assert sorted(r if r == "booked" else "lost" for r in same) == ["booked", "lost"]

    execute_as_owner(
        admin_engine, "UPDATE interviews SET status = 'cancelled', cancelled_at = now()"
    )
    execute_as_owner(admin_engine, "UPDATE interview_offers SET status = 'open'")
    execute_as_owner(admin_engine, "UPDATE interview_slots SET status = 'open'")
    different = _race([(token, first), (token, second)])

    assert sorted(r if r == "booked" else "lost" for r in different) == ["booked", "lost"]
    live = [i for i in interviews(admin_engine, owner.agency_id) if i["status"] == "scheduled"]
    assert len(live) == 1
    assert rows(
        admin_engine, "SELECT count(*) AS n FROM interview_slots WHERE status = 'taken'"
    ) == [{"n": 1}]


def test_four_candidates_racing_for_one_client_time_book_exactly_one(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    job = {"id": sent_submittal(client, owner).job_id}
    people = [sent_submittal(client, owner, name=f"Pat{n} Racer", job=job) for n in range(4)]
    times = [at(scheduling_clock, 3), at(scheduling_clock, 3, hour=18)]
    attempts = []
    for person in people:
        offer = create_offer(client, owner, person.submission_id, times)
        token = link_token(sent, candidate_phone(admin_engine, person.candidate_id))
        attempts += [(token, offer["slots"][0]["id"])]
    # Everyone wants the same first time at the same moment.
    results = _race(attempts)

    assert results.count("booked") == 1 and len(results) == 4
    booked_slots = rows(
        admin_engine, "SELECT starts_at FROM interview_slots WHERE status = 'taken'"
    )
    assert len(booked_slots) == 1


def test_a_cancelled_time_can_be_taken_by_the_other_candidate(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    first = sent_submittal(client, owner)
    second = sent_submittal(client, owner, name="Sam Second", job={"id": first.job_id})
    shared = [at(scheduling_clock, 3)]
    made = book_for(client, owner, sent, admin_engine, first, shared)
    offer_b = create_offer(client, owner, second.submission_id, shared)
    token_b = link_token(sent, candidate_phone(admin_engine, second.candidate_id))
    assert page(client, token_b)["slots"] == []  # taken by the first candidate
    pick(client, token_b, "book", expect=409, slot_id=offer_b["slots"][0]["id"])

    pick(client, made.token, "cancel")  # the first candidate cancels, a day or more ahead

    assert len(page(client, token_b)["slots"]) == 1
    pick(client, token_b, "book", slot_id=offer_b["slots"][0]["id"])
    live = [i for i in interviews(admin_engine, owner.agency_id) if i["status"] == "scheduled"]
    assert [str(i["candidate_id"]) for i in live] == [second.candidate_id]


# --- expiry and the closed submission ------------------------------------


def test_an_expired_link_cannot_book_and_says_so(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    submitted = sent_submittal(client, owner)
    offer = create_offer(client, owner, submitted.submission_id, [at(scheduling_clock, 30)])
    token = link_token(sent, candidate_phone(admin_engine, submitted.candidate_id))

    scheduling_clock.now += timedelta(days=7, minutes=1)

    view = page(client, token)
    assert view["status"] == "expired" and view["slots"] == []
    refused = pick(client, token, "book", expect=409, slot_id=offer["slots"][0]["id"])
    assert "expired" in refused["detail"]
    assert interviews(admin_engine, owner.agency_id) == []


def test_a_link_for_a_withdrawn_submission_is_no_longer_active(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    submitted = sent_submittal(client, owner)
    offer = create_offer(client, owner, submitted.submission_id, [at(scheduling_clock, 3)])
    token = link_token(sent, candidate_phone(admin_engine, submitted.candidate_id))
    client.post(
        f"{API}/submissions/{submitted.submission_id}/withdraw",
        json={"reason": "Role filled"},
        headers=owner.headers,
    )

    assert page(client, token)["status"] == "cancelled"
    pick(client, token, "book", expect=409, slot_id=offer["slots"][0]["id"])


def test_a_submission_closed_after_the_pick_is_checked_under_the_lock(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    submitted = sent_submittal(client, owner)
    offer = create_offer(client, owner, submitted.submission_id, [at(scheduling_clock, 3)])
    token = link_token(sent, candidate_phone(admin_engine, submitted.candidate_id))
    execute_as_owner(admin_engine, "UPDATE submissions SET status = 'rejected'")

    pick(client, token, "book", expect=409, slot_id=offer["slots"][0]["id"])

    assert interviews(admin_engine, owner.agency_id) == []
    assert rows(admin_engine, "SELECT status FROM interview_slots") == [{"status": "open"}]


# --- other times and the calendar file ------------------------------------


def test_asking_for_other_times_flags_the_recruiter_once_an_hour(
    client, owner, sent, calendar, mail, scheduling_clock, admin_engine
):
    submitted = sent_submittal(client, owner)
    create_offer(
        client,
        owner,
        submitted.submission_id,
        [at(scheduling_clock, 3)],
        notes="Recruiter only: internal client concern",
    )
    token = link_token(sent, candidate_phone(admin_engine, submitted.candidate_id))

    view = pick(client, token, "other-times", note="I work nights, any time after 6 pm?")
    pick(client, token, "other-times", note="Or weekends")

    assert view["other_times_requested"] is True and view["status"] == "open"
    (alert,) = [m for m in mail if m.to == owner.email]
    assert alert.subject == "Ravi Kumar needs other interview times"
    assert "any time after 6 pm" in alert.text
    listing = client.get(f"{API}/interviews/needs-scheduling", headers=owner.headers).json()[
        "items"
    ]
    assert [i["reason"] for i in listing] == ["other_times_requested"]
    assert listing[0]["offer"]["other_times_note"] == "Or weekends"

    scheduling_clock.now += timedelta(hours=2)
    pick(client, token, "other-times")
    assert len([m for m in mail if m.to == owner.email]) == 2
    assert "interview_offer.other_times_requested" in actions(admin_engine, owner.agency_id)
    assert "interview_offer.alert_sent" in actions(admin_engine, owner.agency_id)


def test_the_calendar_file_is_an_add_to_calendar_download_with_the_interviews_uid(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    times = [at(scheduling_clock, 3)]
    made = book_first(client, owner, sent, admin_engine, times)
    (interview,) = interviews(admin_engine, owner.agency_id)

    response = client.get(f"{API}/schedule/{made.token}/calendar.ics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    assert 'filename="interview.ics"' in response.headers["content-disposition"]
    lines = unfold(response.text)
    assert "METHOD:PUBLISH" in lines and f"UID:{interview['uid']}" in lines
    assert "SEQUENCE:0" in lines and "SUMMARY:Interview: Senior Java Developer" in lines
    assert f"DTSTART:{times[0].strftime('%Y%m%dT%H%M%SZ')}" in lines
    assert "URL:https://meet.example.com/abc" in lines
    assert "Recruiter only" not in response.text
    assert not any(line.startswith(("ORGANIZER", "ATTENDEE")) for line in lines)
    assert "Ravi" not in response.text and "Contoso" not in response.text


def test_there_is_no_calendar_file_before_booking_or_after_cancelling(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    submitted = sent_submittal(client, owner)
    create_offer(client, owner, submitted.submission_id, [at(scheduling_clock, 3)])
    token = link_token(sent, candidate_phone(admin_engine, submitted.candidate_id))
    assert client.get(f"{API}/schedule/{token}/calendar.ics").status_code == 404
    pick(client, token, "book", slot_id=page(client, token)["slots"][0]["id"])
    assert client.get(f"{API}/schedule/{token}/calendar.ics").status_code == 200

    pick(client, token, "cancel")

    assert client.get(f"{API}/schedule/{token}/calendar.ics").status_code == 404


def test_every_party_has_a_notice_after_booking(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])

    pairs = {(n["kind"], n["audience"]) for n in notices(admin_engine, owner.agency_id)}

    assert pairs == {
        ("invite", "candidate"),
        ("invite", "recruiter"),
        ("invite", "client"),
        ("alert_booked", "recruiter"),
    }
