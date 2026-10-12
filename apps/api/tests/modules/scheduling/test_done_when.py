"""Done when: a candidate books a slot from a text message and all calendars update. The
reminders fire 24 hours and 1 hour before, under a controllable clock."""

from datetime import timedelta

from app.modules.scheduling import calendar_sync
from tests.modules.outreach.helpers import messages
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
from tests.support import API, actions


def test_a_candidate_books_a_slot_from_a_text_and_all_calendars_update(
    client, owner, sent, calendar, mail, scheduling_clock, admin_engine
):
    clock = scheduling_clock
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    times = [at(clock, 3), at(clock, 3, hour=18), at(clock, 4)]

    # 1. The recruiter enters the client's times; the link goes out as a text, through outreach.
    offer = create_offer(client, owner, booked.submission_id, times)
    assert offer["link"] == {
        "sent": True,
        "channel": "sms",
        "block_reason": None,
        "block_text": None,
    }
    (text,) = sent.sms_to(phone)
    assert "interview you for the" in text.body and "30 min video interview" in text.body
    token = link_token(sent, phone)
    link_message = messages(admin_engine, owner.agency_id)[-1]
    assert link_message["channel"] == "sms" and link_message["kind"] == "outreach"
    assert link_message["status"] == "sent" and link_message["to_address"] == phone

    # 2. The candidate opens the link (no login) and sees the open times, not the client.
    view = page(client, token)
    assert view["status"] == "open" and len(view["slots"]) == 3
    assert view["job_title"] == "Senior Java Developer" and view["candidate_first_name"] == "Ravi"
    assert "Client of" not in str(view)  # the client's name stays inside the agency

    # 3. They pick the second time.
    chosen = view["slots"][1]
    result = pick(client, token, "book", slot_id=chosen["id"])
    assert result["status"] == "booked"
    assert result["booking"]["starts_at"].startswith(times[1].strftime("%Y-%m-%dT%H:%M"))

    # The interview row, with the iCalendar identity.
    (interview,) = interviews(admin_engine, owner.agency_id)
    assert interview["status"] == "scheduled" and interview["booked_by"] == "candidate"
    assert interview["starts_at"] == times[1] and interview["ends_at"] == times[1] + timedelta(
        minutes=30
    )
    assert interview["sequence"] == 0 and interview["uid"].endswith("@web.test")
    assert str(interview["recruiter_user_id"]) == owner.user_id

    # The submission moved to `interview` through BS6's status code (logged from/to).
    (submission,) = rows(admin_engine, "SELECT status FROM submissions")
    assert submission["status"] == "interview"
    status_changes = [
        r["metadata"]
        for r in rows(
            admin_engine,
            "SELECT metadata FROM activities WHERE action = 'submission.status_changed'",
        )
    ]
    assert any(m["to"] == "interview" and m["from"] == "applied" for m in status_changes)

    # The calendar: one event on the recruiter's calendar, inviting the client contact only.
    assert calendar.kinds() == ["create"]
    spec = calendar.calls[0][2]
    assert spec.starts_at == times[1] and spec.uid == interview["uid"] and spec.sequence == 0
    assert [who.email for who in spec.attendees] == [booked.client_email]
    assert spec.organizer.email == owner.email
    assert phone not in spec.description and "@example.com" not in spec.description
    assert interview["calendar_provider"] == "fake" and interview["calendar_synced_sequence"] == 0

    # The candidate's confirmation went through outreach (a service message, same thread).
    confirmation = sent.sms_to(phone)[-1]
    assert confirmation.body.startswith("Booked: your video interview for the Senior Java")
    assert f"/i/{token}" in confirmation.body
    service = [m for m in messages(admin_engine, owner.agency_id) if m["kind"] == "service"]
    assert len(service) == 1 and service[0]["status"] == "sent"

    # Every party has a notice row: nobody is left out.
    seen = {(n["kind"], n["audience"], n["status"]) for n in notices(admin_engine, owner.agency_id)}
    assert ("invite", "candidate", "sent") in seen
    assert ("invite", "recruiter", "sent") in seen
    assert ("invite", "client", "sent") in seen
    assert ("alert_booked", "recruiter", "sent") in seen
    heads_up = [m for m in mail if m.to == owner.email]
    assert len(heads_up) == 1 and "Ravi Kumar booked" in heads_up[0].subject
    assert {"interview.booked", "interview.calendar_synced", "interview_offer.booked"} <= set(
        actions(admin_engine, owner.agency_id)
    )

    # 4. Reminders: nothing before 24 hours; one at 24 hours; one at 1 hour; never twice.
    texts_after_booking = len(sent.sms_to(phone))
    clock.now = times[1] - timedelta(hours=25)
    calendar_sync.dispatch()
    assert len(sent.sms_to(phone)) == texts_after_booking

    clock.now = times[1] - timedelta(hours=24)
    calendar_sync.dispatch()
    calendar_sync.dispatch()  # a second run (or a second worker) sends nothing more
    reminder_24 = sent.sms_to(phone)[texts_after_booking:]
    assert len(reminder_24) == 1 and reminder_24[0].body.startswith(
        "Reminder: your video interview"
    )
    assert [m.subject for m in mail if m.to == owner.email and "tomorrow" in m.subject]
    assert [m.subject for m in mail if m.to == booked.client_email and "tomorrow" in m.subject]

    clock.now = times[1] - timedelta(hours=1)
    calendar_sync.dispatch()
    calendar_sync.dispatch()
    reminder_1 = sent.sms_to(phone)[texts_after_booking + 1 :]
    assert len(reminder_1) == 1 and reminder_1[0].body.startswith("Starting soon:")
    assert [m for m in mail if m.to == owner.email and "in about an hour" in m.subject]

    kinds = [(n["kind"], n["audience"]) for n in notices(admin_engine, owner.agency_id)]
    for kind in ("reminder_24h", "reminder_1h"):
        for audience in ("candidate", "recruiter", "client"):
            assert kinds.count((kind, audience)) == 1
    assert calendar.kinds() == ["create"]  # reminders don't touch the calendar
    assert client.get(f"{API}/interviews", headers=owner.headers).json()["counts"]["upcoming"] == 1
