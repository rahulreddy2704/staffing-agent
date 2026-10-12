"""The iCalendar builder (RFC 5545), the pasted-times parser and the slot rules. No database."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.errors import DomainError
from app.modules.scheduling import formatting, ics, slots
from app.modules.scheduling.models import InterviewType
from app.modules.scheduling.providers.base import Attendee, EventSpec

NOW = datetime(2026, 10, 10, 15, 0, tzinfo=UTC)


def spec(**overrides) -> EventSpec:
    values = {
        "uid": "0f3a9c1d2b4e4c6f8a7b1c2d3e4f5a6b@app.example.com",
        "sequence": 0,
        "title": "Interview: Ravi Kumar - Java Developer",
        "description": "Video interview with Ravi Kumar.",
        "starts_at": datetime(2026, 10, 14, 19, 0, tzinfo=UTC),
        "ends_at": datetime(2026, 10, 14, 19, 30, tzinfo=UTC),
        "timezone": "America/Chicago",
        "organizer": Attendee("olivia@agency.example", "Olivia Owner"),
        "attendees": (Attendee("priya@contoso.example", "Priya Shah"),),
        "meeting_link": "https://meet.example.com/abc",
    }
    return EventSpec(**(values | overrides))


def unfold(text: str) -> list[str]:
    """Content lines as a calendar app reads them: CRLF-separated, continuations rejoined."""
    assert text.endswith("\r\n") and "\n" not in text.replace("\r\n", "")
    out: list[str] = []
    for line in text.split("\r\n")[:-1]:
        if line.startswith(" "):
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def test_a_request_carries_uid_sequence_times_organizer_and_attendees():
    lines = unfold(ics.build(spec(), "REQUEST", now=NOW))

    assert lines[0] == "BEGIN:VCALENDAR" and lines[-1] == "END:VCALENDAR"
    assert "VERSION:2.0" in lines and "METHOD:REQUEST" in lines
    assert "UID:0f3a9c1d2b4e4c6f8a7b1c2d3e4f5a6b@app.example.com" in lines
    assert "SEQUENCE:0" in lines
    assert "DTSTAMP:20261010T150000Z" in lines
    assert "DTSTART:20261014T190000Z" in lines and "DTEND:20261014T193000Z" in lines
    assert "STATUS:CONFIRMED" in lines and "TRANSP:OPAQUE" in lines
    assert "URL:https://meet.example.com/abc" in lines
    assert "ORGANIZER;CN=Olivia Owner:mailto:olivia@agency.example" in lines
    (attendee,) = [line for line in lines if line.startswith("ATTENDEE")]
    assert attendee.endswith(":mailto:priya@contoso.example")
    assert (
        "ROLE=REQ-PARTICIPANT" in attendee
        and "RSVP=TRUE" in attendee
        and "CN=Priya Shah" in attendee
    )
    assert lines.count("BEGIN:VEVENT") == 1 and lines.count("END:VEVENT") == 1


def test_a_cancel_outranks_the_request_it_cancels():
    request = unfold(ics.build(spec(sequence=1), "REQUEST", now=NOW))
    cancel = unfold(ics.build(spec(sequence=2), "CANCEL", now=NOW))

    assert "METHOD:CANCEL" in cancel and "STATUS:CANCELLED" in cancel
    assert "SEQUENCE:2" in cancel and "SEQUENCE:1" in request
    uid = next(line for line in cancel if line.startswith("UID:"))
    assert uid in request  # the same event
    assert any(line.startswith("ATTENDEE") for line in cancel)


def test_a_published_file_has_no_organizer_or_attendees():
    lines = unfold(ics.build(spec(), "PUBLISH", now=NOW))

    assert "METHOD:PUBLISH" in lines
    assert not any(line.startswith(("ORGANIZER", "ATTENDEE")) for line in lines)


def test_text_is_escaped_so_a_title_cannot_add_properties():
    hostile = spec(
        title="Hi, there; friend\r\nATTENDEE:mailto:evil@example.com",
        description="Line one\nLine two \\ backslash",
        organizer=Attendee("o@agency.example", 'Olivia "O" Owner; Esq'),
    )
    lines = unfold(ics.build(hostile, "REQUEST", now=NOW))

    assert r"SUMMARY:Hi\, there\; friend\nATTENDEE:mailto:evil@example.com" in lines
    assert not any("evil" in line for line in lines if line.startswith("ATTENDEE"))
    assert r"DESCRIPTION:Line one\nLine two \\ backslash" in lines
    organizer = next(line for line in lines if line.startswith("ORGANIZER"))
    assert organizer == 'ORGANIZER;CN="Olivia O Owner; Esq":mailto:o@agency.example'


def test_long_lines_fold_at_75_octets_without_splitting_a_character():
    long = spec(description="é" * 120 + " " + "x" * 200)
    text = ics.build(long, "REQUEST", now=NOW)

    for physical in text.split("\r\n")[:-1]:
        assert len(physical.encode()) <= 75, physical
    description = next(line for line in unfold(text) if line.startswith("DESCRIPTION"))
    assert description == "DESCRIPTION:" + "é" * 120 + " " + "x" * 200


def test_an_unknown_method_is_refused():
    with pytest.raises(ValueError):
        ics.build(spec(), "REPLY", now=NOW)


def test_times_read_in_the_interviews_zone_with_the_zone_name():
    start = datetime(2026, 10, 14, 19, 0, tzinfo=UTC)
    end = start + timedelta(minutes=30)

    assert formatting.when(start, "America/Chicago") == "Wed Oct 14, 2:00 PM CDT"
    assert (
        formatting.when_range(start, end, "America/Chicago") == "Wed Oct 14, 2:00 PM - 2:30 PM CDT"
    )
    assert formatting.when(datetime(2026, 12, 1, 17, 5, tzinfo=UTC), "America/New_York") == (
        "Tue Dec 1, 12:05 PM EST"
    )
    assert formatting.TYPE_LABELS[InterviewType.ONSITE] == "on-site interview"


# --- pasted times ------------------------------------

TODAY = date(2026, 10, 10)  # a Saturday


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("2026-10-14 14:00", datetime(2026, 10, 14, 14, 0)),
        ("2026-10-14T09:30", datetime(2026, 10, 14, 9, 30)),
        ("Oct 14 2pm", datetime(2026, 10, 14, 14, 0)),
        ("Tue Oct 14 at 2:30 PM", datetime(2026, 10, 14, 14, 30)),
        ("October 14th, 2:00 PM", datetime(2026, 10, 14, 14, 0)),
        ("10/14 2pm", datetime(2026, 10, 14, 14, 0)),
        ("10/14/2026 14:00", datetime(2026, 10, 14, 14, 0)),
        ("14 Oct 9:30am", datetime(2026, 10, 14, 9, 30)),
        ("Tuesday 2pm", datetime(2026, 10, 13, 14, 0)),  # the next Tuesday
        ("Mon 12pm", datetime(2026, 10, 12, 12, 0)),
        ("Jan 5 10am", datetime(2027, 1, 5, 10, 0)),  # already past this year: next year
        ("- Oct 15 noon", datetime(2026, 10, 15, 12, 0)),
    ],
)
def test_one_time_per_line_in_common_formats(line, expected):
    parsed = slots.parse_text(line, TODAY)

    assert [s.starts_at for s in parsed.slots] == [expected], parsed
    assert parsed.skipped == []


def test_a_range_gives_the_start_and_the_length():
    parsed = slots.parse_text("Oct 14, 2-3pm\nOct 15 10:00 AM - 11:00 AM\nOct 16 11-12pm", TODAY)

    assert [s.starts_at for s in parsed.slots] == [
        datetime(2026, 10, 14, 14, 0),
        datetime(2026, 10, 15, 10, 0),
        datetime(2026, 10, 16, 11, 0),
    ]
    assert parsed.duration_minutes == 60  # every range agrees


def test_ranges_of_different_lengths_leave_the_length_to_the_recruiter():
    parsed = slots.parse_text("Oct 14 2-3pm\nOct 15 2-2:30pm", TODAY)

    assert len(parsed.slots) == 2 and parsed.duration_minutes is None


def test_lines_that_cannot_be_read_are_returned_not_guessed():
    parsed = slots.parse_text("Oct 14 2pm\nsometime next week\nOct 99 2pm\n2pm\n\n", TODAY)

    assert [s.starts_at for s in parsed.slots] == [datetime(2026, 10, 14, 14, 0)]
    assert parsed.skipped == ["sometime next week", "Oct 99 2pm", "2pm"]


def test_a_list_separated_by_semicolons_and_duplicates():
    parsed = slots.parse_text("Oct 14 2pm; Oct 15 3pm; Oct 14 2:00 PM", TODAY)

    assert [s.starts_at for s in parsed.slots] == [
        datetime(2026, 10, 14, 14, 0),
        datetime(2026, 10, 15, 15, 0),
    ]


# --- validation ------------------------------------


def test_times_are_read_in_the_zone_and_returned_in_utc_in_order():
    pairs = slots.normalize(
        [datetime(2026, 10, 15, 9, 0), datetime(2026, 10, 14, 14, 0)], "America/Chicago", 45, NOW
    )

    assert pairs == [
        (datetime(2026, 10, 14, 19, 0, tzinfo=UTC), datetime(2026, 10, 14, 19, 45, tzinfo=UTC)),
        (datetime(2026, 10, 15, 14, 0, tzinfo=UTC), datetime(2026, 10, 15, 14, 45, tzinfo=UTC)),
    ]


def test_a_time_with_an_offset_is_taken_as_given():
    (pair,) = slots.normalize(
        [datetime.fromisoformat("2026-10-14T14:00:00-05:00")], "America/New_York", 30, NOW
    )

    assert pair[0] == datetime(2026, 10, 14, 19, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("starts", "message"),
    [
        ([], "Add at least one time."),
        ([datetime(2026, 10, 10, 10, 30)], "at least an hour from now"),  # 30 minutes ahead
        ([datetime(2026, 10, 9, 9, 0)], "at least an hour from now"),
        ([datetime(2027, 3, 1, 9, 0)], "at most 90 days"),
        ([datetime(2026, 10, 14, 14, 0)] * 2, "listed twice"),
        ([datetime(2026, 10, 14, h) for h in range(8, 19)], "at most 10"),
    ],
)
def test_bad_times_are_refused_with_a_reason(starts, message):
    with pytest.raises(DomainError, match=message):
        slots.normalize(starts, "America/Chicago", 30, NOW)


def test_a_time_that_does_not_exist_is_refused():
    # Clocks in New York jump from 2:00 to 3:00 on 14 March 2027.
    with pytest.raises(DomainError, match="doesn't exist"):
        slots.to_utc(datetime(2027, 3, 14, 2, 30), "America/New_York")


def test_an_unknown_zone_is_refused():
    with pytest.raises(DomainError, match="isn't a time zone"):
        slots.zone("Mars/Olympus")
