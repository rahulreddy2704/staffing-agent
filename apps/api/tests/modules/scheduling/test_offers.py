"""Offering the client's times: validation, the link through outreach (consent, opt-outs, quiet
hours, limits), replacing and cancelling offers, and pasted times."""

import uuid
from datetime import timedelta

import pytest

from app.modules.outreach import delivery
from tests.modules.outreach.helpers import messages, ready, text_in
from tests.modules.scheduling.helpers import (
    at,
    candidate_phone,
    create_offer,
    link_token,
    page,
    pick,
    rows,
    sent_submittal,
)
from tests.modules.submittals.helpers import candidate, client_company, client_job, make
from tests.support import API, actions, execute_as_owner, invite_and_accept, signup


def post(client, owner, path, body=None, expect=200):
    response = client.post(f"{API}{path}", json=body or {}, headers=owner.headers)
    assert response.status_code == expect, response.text
    return response.json()


def test_the_link_goes_out_as_outreach_with_the_opt_out_line_and_is_logged(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)

    offer = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])

    (text,) = sent.sms_to(phone)
    assert text.body.startswith(
        "Acme Staffing: Hi Ravi, good news"
    )  # the first text names the agency
    assert text.body.rstrip().endswith("Reply STOP to opt out.")
    assert f"http://web.test/i/{link_token(sent, phone)}" in text.body
    (message,) = messages(admin_engine, owner.agency_id)
    assert message["kind"] == "outreach" and message["job_id"] is not None
    assert str(message["candidate_id"]) == booked.candidate_id
    assert offer["status"] == "open" and offer["link"]["sent"] is True
    assert offer["slots"][0]["available"] is True and offer["created_by"]["id"] == owner.user_id
    assert offer["client_contact_email"] == booked.client_email  # the client's contact on file
    done = actions(admin_engine, owner.agency_id)
    assert {
        "interview_offer.created",
        "interview_offer.link_queued",
        "outreach_message.sent",
    } <= set(done)


def test_the_link_goes_by_email_when_the_candidate_has_not_agreed_to_texts(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner, sms_opt_in=False)

    offer = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])

    assert offer["link"]["channel"] == "email" and sent.sms == []
    (email,) = sent.email
    assert email.subject == "Pick a time to interview: Senior Java Developer"
    assert "/i/" in email.text and "The link works for 7 days." in email.text
    assert "Unsubscribe" in email.text  # outreach's footer: CAN-SPAM applies to this email too


def test_a_candidate_who_opted_out_everywhere_gets_no_link_and_the_recruiter_is_told_why(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner, email_opt_out=True)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    text_in(client, phone, "STOP", sid="SM-stop")
    sent.sms.clear()

    offer = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])

    assert offer["link"]["sent"] is False and offer["link"]["block_reason"] == "opted_out"
    assert "opted out" in offer["link"]["block_text"]
    assert sent.sms == [] and sent.email == []
    assert "interview_offer.link_blocked" in actions(admin_engine, owner.agency_id)
    refused = client.post(f"{API}/interview-offers/{offer['id']}/resend", headers=owner.headers)
    assert refused.status_code == 400 and "opted out" in refused.json()["detail"]


def test_a_candidate_with_no_consent_and_no_email_gets_no_link(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner, sms_opt_in=False, email_opt_out=True)

    offer = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])

    assert offer["link"]["block_reason"] == "opted_out"  # the strongest reason wins
    assert sent.sms == [] and sent.email == []


def test_a_text_at_night_waits_for_quiet_hours_to_end(
    client, owner, sent, scheduling_clock, admin_engine
):
    scheduling_clock.now = scheduling_clock.now.replace(hour=4)  # 11 pm in Texas
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)

    offer = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])

    assert offer["link"]["sent"] is True and sent.sms == []
    (message,) = messages(admin_engine, owner.agency_id)
    assert message["status"] == "scheduled" and message["send_after"] is not None
    scheduling_clock.now = scheduling_clock.now.replace(hour=15)  # 10 am
    delivery.dispatch_due()
    assert len(sent.sms_to(phone)) == 1


def test_the_per_candidate_limit_applies_to_the_link(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    ready(client, owner, daily_limit=1, weekly_limit=1)
    first = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])
    assert first["link"]["sent"] is True

    # A second link the same day is a second message we start: refused.
    again = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 4)])

    assert again["link"] == {
        "sent": False,
        "channel": None,
        "block_reason": "limit_reached",
        "block_text": "This candidate already got the most messages allowed for now.",
    }
    assert len(sent.sms_to(phone)) == 1


def test_the_confirmation_still_goes_out_at_the_limit(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    ready(client, owner, daily_limit=1, weekly_limit=1)
    create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])
    token = link_token(sent, phone)

    pick(client, token, "book", slot_id=page(client, token)["slots"][0]["id"])

    assert [m.body.split(":")[0] for m in sent.sms_to(phone)] == [
        "Acme Staffing",  # the link (it names the agency: the first text in the thread)
        "Booked",
    ]


def test_a_link_in_reply_to_a_candidate_who_just_texted_needs_no_consent(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner, sms_opt_in=False, email_opt_out=True)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    text_in(client, phone, "Hi, is the Java role still open?", sid="SM-hello")

    offer = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])

    assert offer["link"]["sent"] is True and offer["link"]["channel"] == "sms"
    last = messages(admin_engine, owner.agency_id)[-1]
    assert last["kind"] == "reply" and len(sent.sms_to(phone)) == 1


def test_a_new_offer_replaces_the_open_one(client, owner, sent, scheduling_clock, admin_engine):
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    first = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])
    old_token = link_token(sent, phone)

    second = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 4)])

    assert page(client, old_token)["status"] == "cancelled"
    pick(client, old_token, "book", expect=409, slot_id=first["slots"][0]["id"])
    assert page(client, link_token(sent, phone))["status"] == "open"
    states = rows(admin_engine, "SELECT status FROM interview_offers ORDER BY created_at")
    assert [s["status"] for s in states] == ["cancelled", "open"]
    old_slot = rows(
        admin_engine, "SELECT status FROM interview_slots WHERE offer_id = :o", o=first["id"]
    )
    assert old_slot == [{"status": "withdrawn"}]
    listing = client.get(
        f"{API}/interview-offers",
        params={"submission_id": booked.submission_id},
        headers=owner.headers,
    ).json()
    assert [o["id"] for o in listing] == [second["id"], first["id"]]
    assert "interview_offer.replaced" in actions(admin_engine, owner.agency_id)


def test_cancelling_an_offer_withdraws_its_times_and_kills_the_link(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    offer = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])

    cancelled = post(client, owner, f"/interview-offers/{offer['id']}/cancel")

    assert cancelled["status"] == "cancelled" and cancelled["slots"][0]["status"] == "withdrawn"
    assert page(client, link_token(sent, phone))["status"] == "cancelled"
    assert page(client, link_token(sent, phone))["slots"] == []
    post(client, owner, f"/interview-offers/{offer['id']}/resend", expect=409)
    post(client, owner, f"/interview-offers/{offer['id']}/cancel")  # idempotent


def test_resending_sends_the_same_link_again(client, owner, sent, scheduling_clock, admin_engine):
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    offer = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])

    post(client, owner, f"/interview-offers/{offer['id']}/resend")

    first, second = sent.sms_to(phone)
    assert link_token(sent, phone) in first.body and link_token(sent, phone) in second.body


def test_an_expired_offer_cannot_be_resent_or_booked(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    offer = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 20)])
    token = link_token(sent, phone)

    scheduling_clock.now += timedelta(days=8)  # past the 7-day link window

    assert page(client, token)["status"] == "expired" and page(client, token)["slots"] == []
    assert (
        client.get(f"{API}/interview-offers/{offer['id']}", headers=owner.headers).json()["status"]
        == "expired"
    )
    pick(client, token, "book", expect=409, slot_id=offer["slots"][0]["id"])
    post(client, owner, f"/interview-offers/{offer['id']}/resend", expect=409)


def test_the_link_window_is_the_agencys_setting_and_never_outlasts_the_last_time(
    client, owner, sent, scheduling_clock, admin_engine
):
    post_settings = client.patch(
        f"{API}/scheduling/settings", json={"link_days": 3}, headers=owner.headers
    )
    assert post_settings.status_code == 200
    booked = sent_submittal(client, owner)

    short = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 1)])
    long = create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 30)])

    assert short["expires_at"].startswith(at(scheduling_clock, 1).strftime("%Y-%m-%dT%H:%M"))
    assert long["expires_at"].startswith(
        (scheduling_clock.now + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
    )


# --- validation ------------------------------------


def test_only_a_submittal_that_reached_the_client_can_be_scheduled(client, owner, scheduling_clock):
    ready(client, owner)
    company = client_company(client, owner)
    job = client_job(client, owner, company["id"])
    pending = make(client, owner, job["id"], candidate(owner, sms_opt_in=True))

    response = create_offer(client, owner, pending["id"], [at(scheduling_clock, 3)], expect=400)

    assert "Send the submittal to the client" in response["detail"]


def test_a_withdrawn_submission_is_closed(client, owner, scheduling_clock):
    booked = sent_submittal(client, owner)
    client.post(
        f"{API}/submissions/{booked.submission_id}/withdraw",
        json={"reason": "Filled"},
        headers=owner.headers,
    )

    response = create_offer(
        client, owner, booked.submission_id, [at(scheduling_clock, 3)], expect=400
    )

    assert "closed" in response["detail"]


def test_a_do_not_use_candidate_is_refused(client, owner, scheduling_clock, admin_engine):
    booked = sent_submittal(client, owner)
    execute_as_owner(admin_engine, "UPDATE candidates SET status = 'do_not_use'")

    response = create_offer(
        client, owner, booked.submission_id, [at(scheduling_clock, 3)], expect=400
    )

    assert "do not use" in response["detail"]


@pytest.mark.parametrize(
    ("override", "expect", "message"),
    [
        ({"interview_type": "onsite", "meeting_link": None}, 400, "address for an on-site"),
        ({"interview_type": "video", "meeting_link": None}, 400, "meeting link for a video"),
        ({"meeting_link": "javascript:alert(1)"}, 422, "web link"),
        ({"meeting_link": "https://a b"}, 422, "web link"),
        ({"timezone": "Mars/Base"}, 422, "time zone"),
        ({"duration_minutes": 5}, 422, ""),
        ({"channel": "carrier-pigeon"}, 422, ""),
        ({"client_contact_email": "not-an-email"}, 422, ""),
        ({"unknown": 1}, 422, ""),
    ],
)
def test_bad_offers_are_refused(client, owner, scheduling_clock, override, expect, message):
    booked = sent_submittal(client, owner)

    response = create_offer(
        client, owner, booked.submission_id, [at(scheduling_clock, 3)], expect=expect, **override
    )

    assert message in str(response["detail"])


def test_times_must_be_in_the_future_distinct_and_few(client, owner, scheduling_clock):
    booked = sent_submittal(client, owner)
    soon = scheduling_clock.now + timedelta(minutes=30)

    def refused(moments, message):
        body = create_offer(client, owner, booked.submission_id, moments, expect=400)
        assert message in body["detail"]

    refused([soon], "at least an hour from now")
    refused([at(scheduling_clock, 3)] * 2, "listed twice")
    refused([at(scheduling_clock, 120)], "at most 90 days")
    too_many = [at(scheduling_clock, 3) + timedelta(hours=i) for i in range(11)]
    create_offer(client, owner, booked.submission_id, too_many, expect=422)
    create_offer(client, owner, booked.submission_id, [], expect=422)


def test_a_time_without_an_offset_is_read_in_the_offers_zone(client, owner, scheduling_clock):
    booked = sent_submittal(client, owner)
    local = (scheduling_clock.now + timedelta(days=3)).replace(hour=14, minute=0, tzinfo=None)

    offer = create_offer(
        client,
        owner,
        booked.submission_id,
        [],
        slots=[{"starts_at": local.isoformat()}],
        timezone="America/Chicago",
    )

    start = offer["slots"][0]["starts_at"]
    assert start[11:16] in (
        "19:00",
        "20:00",
    )  # 2 pm Central is 19:00 UTC in summer, 20:00 in winter


def test_an_unknown_submission_is_a_404_and_another_agencys_is_invisible(
    client, owner, scheduling_clock
):
    create_offer(client, owner, str(uuid.uuid4()), [at(scheduling_clock, 3)], expect=404)
    other = signup(client, agency_name="Other Staffing")
    theirs = sent_submittal(client, other)

    create_offer(client, owner, theirs.submission_id, [at(scheduling_clock, 3)], expect=404)


def test_an_interview_already_booked_blocks_a_second_offer(
    client, owner, sent, scheduling_clock, admin_engine
):
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    create_offer(client, owner, booked.submission_id, [at(scheduling_clock, 3)])
    token = link_token(sent, phone)
    pick(client, token, "book", slot_id=page(client, token)["slots"][0]["id"])

    response = create_offer(
        client, owner, booked.submission_id, [at(scheduling_clock, 4)], expect=409
    )

    assert "already booked" in response["detail"]


# --- pasted times ------------------------------------


def test_pasted_times_are_read_for_review_and_what_was_not_understood_is_returned(
    client, owner, scheduling_clock
):
    pasted = "Tue Oct 14 at 2pm\nOct 15, 3-4pm\nwhenever works\n2026-10-16 09:30"

    result = post(client, owner, "/interview-offers/parse-slots", {"text": pasted})

    assert result["timezone"] == "America/New_York"  # the agency's default
    assert [s["starts_at"][5:] for s in result["slots"]] == [
        "10-14T14:00",
        "10-15T15:00",
        "10-16T09:30",
    ]
    assert result["skipped"] == ["whenever works"]
    assert result["duration_minutes"] == 60  # the one range pasted ("3-4pm")
    chosen = post(
        client,
        owner,
        "/interview-offers/parse-slots",
        {"text": "Oct 20 2-3pm", "timezone": "America/Chicago"},
    )
    assert chosen["timezone"] == "America/Chicago" and chosen["duration_minutes"] == 60
    post(client, owner, "/interview-offers/parse-slots", {"text": ""}, expect=422)


def test_the_default_zone_and_reminders_are_settings_an_admin_changes(client, owner):
    recruiter = invite_and_accept(client, owner)
    assert client.get(f"{API}/scheduling/settings", headers=recruiter.headers).json() == {
        "default_timezone": "America/New_York",
        "reminder_24h": True,
        "reminder_1h": True,
        "remind_client": True,
        "link_days": 7,
        "candidate_cutoff_hours": 24,
        "no_show_flag_count": 2,
    }
    body = {
        "default_timezone": "America/Los_Angeles",
        "reminder_1h": False,
        "candidate_cutoff_hours": 48,
    }

    assert (
        client.patch(f"{API}/scheduling/settings", json=body, headers=recruiter.headers).status_code
        == 403
    )
    saved = client.patch(f"{API}/scheduling/settings", json=body, headers=owner.headers)

    assert saved.status_code == 200
    assert (
        saved.json()["default_timezone"] == "America/Los_Angeles"
        and saved.json()["reminder_1h"] is False
    )
    assert saved.json()["reminder_24h"] is True  # untouched
    bad = client.patch(
        f"{API}/scheduling/settings", json={"default_timezone": "Nowhere"}, headers=owner.headers
    )
    assert bad.status_code == 422
    assert (
        client.patch(
            f"{API}/scheduling/settings", json={"link_days": 0}, headers=owner.headers
        ).status_code
        == 422
    )
