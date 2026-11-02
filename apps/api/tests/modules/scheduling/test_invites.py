"""The built-in provider: with no calendar connected, the invite is an emailed .ics (METHOD:REQUEST
or CANCEL, with UID and SEQUENCE) to the recruiter and the client contact. The candidate's copy is
the outreach confirmation, with a link that downloads the file."""

import email
from datetime import UTC, datetime, timedelta
from email import policy
from zoneinfo import ZoneInfo

from app.modules.integrations.email_sender import EmailDeliveryError
from app.modules.integrations.errors import ServiceUnavailableError
from app.modules.integrations.smtp_sender import build_message
from app.modules.scheduling import calendar_sync
from tests.modules.scheduling.flows import book_first, interview_row, recruiter_call
from tests.modules.scheduling.helpers import at, clock_text, notices, rows
from tests.modules.scheduling.test_ics_slots import unfold
from tests.modules.submissions.helpers import connect_mailbox
from tests.support import actions


def invite_of(message) -> list[str]:
    (attachment,) = message.attachments
    assert attachment.filename == "invite.ics"
    return unfold(attachment.data.decode())


def invites(mail, to):
    return [m for m in mail if m.to == to and m.attachments]


def test_without_a_calendar_the_recruiter_and_client_get_an_ics_request_by_email(
    client, owner, sent, mail, scheduling_clock, admin_engine
):
    times = [at(scheduling_clock, 3)]

    made = book_first(client, owner, sent, admin_engine, times)

    (mine,) = invites(mail, owner.email)
    (theirs,) = invites(mail, made.sent.client_email)
    assert mine.attachments[0].content_type == "text/calendar; method=REQUEST; charset=UTF-8"
    local = times[0].astimezone(ZoneInfo("America/Chicago"))  # the day follows the test clock
    assert mine.subject == (
        "Interview: Ravi Kumar - Senior Java Developer "
        f"({local:%a %b} {local.day}, {clock_text(times[0])})"
    )
    assert "Join: https://meet.example.com/abc" in mine.text
    assert local.strftime("%a") in mine.text  # the weekday of the interview, whatever it is
    lines = invite_of(theirs)
    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert "METHOD:REQUEST" in lines and f"UID:{row['uid']}" in lines and "SEQUENCE:0" in lines
    assert f"DTSTART:{times[0].strftime('%Y%m%dT%H%M%SZ')}" in lines
    assert f"ORGANIZER;CN=Olivia Owner:mailto:{owner.email}" in lines
    attendee = next(line for line in lines if line.startswith("ATTENDEE"))
    assert attendee.endswith("mailto:priya@contoso.example") and "CN=Priya Shah" in attendee
    # The candidate is never an attendee and never emailed the file directly.
    assert not [m for m in mail if m.to.endswith("@example.com") and "ravi" in m.to]
    assert "ravi" not in "\n".join(lines).lower() or "Ravi Kumar" in "\n".join(lines)
    assert not any("phone" in line.lower() or "+1512" in line for line in lines)
    assert row["calendar_provider"] == "ics_email" and row["calendar_event_id"] == row["uid"]
    (candidate_notice,) = [
        n
        for n in notices(admin_engine, owner.agency_id)
        if n["kind"] == "invite" and n["audience"] == "candidate"
    ]
    assert candidate_notice["channel"] == "sms" and candidate_notice["outreach_message_id"]


def test_a_reschedule_and_a_cancel_are_a_higher_sequence_of_the_same_event(
    client, owner, sent, mail, scheduling_clock, admin_engine
):
    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])
    row = interview_row(admin_engine, owner.agency_id, made.interview_id)

    recruiter_call(
        client,
        owner,
        made.interview_id,
        "reschedule",
        starts_at=at(scheduling_clock, 6).isoformat(),
    )
    recruiter_call(client, owner, made.interview_id, "cancel")

    sequence = {}
    for message in invites(mail, made.sent.client_email):
        lines = invite_of(message)
        method = next(line for line in lines if line.startswith("METHOD:"))
        number = next(line for line in lines if line.startswith("SEQUENCE:"))
        assert f"UID:{row['uid']}" in lines  # one event throughout
        sequence[number] = (method, message.subject)
    assert sorted(sequence) == ["SEQUENCE:0", "SEQUENCE:1", "SEQUENCE:2"]
    assert sequence["SEQUENCE:0"][0] == "METHOD:REQUEST"
    assert sequence["SEQUENCE:1"][0] == "METHOD:REQUEST" and sequence["SEQUENCE:1"][1].startswith(
        "Updated: "
    )
    assert sequence["SEQUENCE:2"][0] == "METHOD:CANCEL" and sequence["SEQUENCE:2"][1].startswith(
        "Cancelled: "
    )
    cancel_lines = invite_of(invites(mail, owner.email)[-1])
    assert "STATUS:CANCELLED" in cancel_lines and "SEQUENCE:2" in cancel_lines
    done = [n["kind"] for n in notices(admin_engine, owner.agency_id) if n["audience"] == "client"]
    assert done == ["invite", "update", "cancel"]


def test_with_a_connected_mailbox_the_invite_goes_from_it_with_the_calendar_part(
    client, owner, sent, smtp, mail, scheduling_clock, admin_engine
):
    connect_mailbox(client, owner)
    smtp.sent.clear()

    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])

    mine, theirs = sorted(
        (m for m in smtp.sent if m[1].attachments), key=lambda sent_mail: sent_mail[1].to
    )
    assert {mine[1].to, theirs[1].to} == {owner.email, made.sent.client_email}
    outgoing = theirs[1]
    assert outgoing.from_email != "" and outgoing.cc is None
    parsed = email.message_from_bytes(bytes(build_message(outgoing)), policy=policy.default)
    (part,) = [p for p in parsed.walk() if p.get_content_type() == "text/calendar"]
    assert part.get_param("method") == "REQUEST" and part.get_filename() == "invite.ics"
    assert "METHOD:REQUEST" in part.get_content()
    assert [m for m in mail if m.attachments] == []  # not the platform sender


def test_a_failed_invite_email_is_recorded_and_retried_by_the_dispatcher(
    client, owner, sent, mail, scheduling_clock, admin_engine, monkeypatch
):
    sends = {"fail": True}

    class Flaky:
        def send(self, message):
            if sends["fail"]:
                raise EmailDeliveryError("SendGrid rate limited the email")
            mail.append(message)

    monkeypatch.setattr(
        "app.modules.scheduling.providers.ics_email.get_email_sender", lambda: Flaky()
    )

    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])

    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert row["calendar_synced_sequence"] is None  # nothing went out: it is still owed
    assert "invite emails couldn't be sent" in row["calendar_error"]
    assert "interview.calendar_failed" in actions(admin_engine, owner.agency_id)
    invite_notices = [n for n in notices(admin_engine, owner.agency_id) if n["kind"] == "invite"]
    assert [n["audience"] for n in invite_notices] == ["candidate"]  # the outreach text only
    (heads_up,) = [n for n in notices(admin_engine, owner.agency_id) if n["kind"] == "alert_booked"]
    assert heads_up["status"] == "failed" and "rate limited" in heads_up["detail"]

    sends["fail"] = False
    scheduling_clock.now = datetime.now(UTC) + timedelta(minutes=5)
    assert calendar_sync.dispatch() == 1

    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert row["calendar_synced_sequence"] == 0 and row["calendar_error"] is None
    assert len(invites(mail, owner.email)) == 1 and len(invites(mail, made.sent.client_email)) == 1


def test_one_unreachable_address_does_not_stop_the_others(
    client, owner, sent, mail, scheduling_clock, admin_engine, monkeypatch
):
    class OneBad:
        def send(self, message):
            if message.to == "priya@contoso.example":
                raise EmailDeliveryError("mailbox full")
            mail.append(message)

    monkeypatch.setattr(
        "app.modules.scheduling.providers.ics_email.get_email_sender", lambda: OneBad()
    )

    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])

    assert len(invites(mail, owner.email)) == 1 and invites(mail, made.sent.client_email) == []
    by_audience = {
        n["audience"]: (n["status"], n["detail"])
        for n in notices(admin_engine, owner.agency_id)
        if n["kind"] == "invite"
    }
    assert by_audience["recruiter"] == ("sent", "ics_email")
    assert by_audience["client"] == ("failed", "mailbox full")
    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert row["calendar_synced_sequence"] == 0  # the interview is on the recruiter's calendar


def test_a_mailbox_that_cannot_send_fails_the_invite_without_breaking_the_booking(
    client, owner, sent, smtp, scheduling_clock, admin_engine
):
    connect_mailbox(client, owner)
    smtp.failures = [ServiceUnavailableError("The mail server asked to try again later.")] * 4

    made = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])

    row = interview_row(admin_engine, owner.agency_id, made.interview_id)
    assert row["status"] == "scheduled"  # the candidate's booking stands
    assert row["calendar_synced_sequence"] is None and row["calendar_error"]
    assert rows(admin_engine, "SELECT status FROM submissions") == [{"status": "interview"}]
