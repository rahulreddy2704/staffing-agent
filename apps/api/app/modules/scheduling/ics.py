"""iCalendar (RFC 5545) invites: METHOD:REQUEST, METHOD:CANCEL, and METHOD:PUBLISH for the file a
candidate downloads. Times are written in UTC, so no VTIMEZONE is needed.

UID stays the same for an interview's life and SEQUENCE rises with each change, which is how a
calendar knows a new REQUEST updates the event it already has, and that a CANCEL (with a higher
SEQUENCE) removes it. Text is escaped, and lines are folded at 75 octets on character
boundaries, with CRLF line ends.
"""

import re
from datetime import UTC, datetime

from app.modules.scheduling.providers.base import Attendee, EventSpec

PRODID = "-//StaffPilot//Interview scheduling//EN"
METHODS = ("REQUEST", "CANCEL", "PUBLISH")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def escape_text(value: str) -> str:
    value = _CONTROL.sub("", value).replace("\r\n", "\n").replace("\r", "\n")
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _param(value: str) -> str:
    """A parameter value (CN): no quotes or control characters, quoted when it has punctuation."""
    value = _CONTROL.sub("", value).replace('"', "").replace("\n", " ").replace("\r", " ").strip()
    return f'"{value}"' if re.search(r"[;:,]", value) else value


def fold(line: str) -> str:
    """Fold a content line to at most 75 octets per physical line (continuations start with a
    space, which counts toward their 75)."""
    out, current, size = [], "", 0
    for char in line:
        width = len(char.encode())
        limit = 75 if not out else 74
        if size + width > limit:
            out.append(current)
            current, size = "", 0
        current += char
        size += width
    out.append(current)
    return "\r\n ".join(out)


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _person(prop: str, who: Attendee, *, attendee: bool) -> str:
    params = f";CN={_param(who.name)}" if who.name else ""
    if attendee:
        params += ";CUTYPE=INDIVIDUAL;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE"
    return f"{prop}{params}:mailto:{_CONTROL.sub('', who.email).strip()}"


def build(spec: EventSpec, method: str, *, now: datetime) -> str:
    """One VCALENDAR with one VEVENT. REQUEST and CANCEL carry the organizer and attendees;
    PUBLISH (an attachment-free "Add to calendar") carries neither."""
    if method not in METHODS:
        raise ValueError(f"unknown iCalendar method {method!r}")
    cancelled = method == "CANCEL"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        f"METHOD:{method}",
        "BEGIN:VEVENT",
        f"UID:{_CONTROL.sub('', spec.uid)}",
        f"SEQUENCE:{spec.sequence}",
        f"DTSTAMP:{stamp(now)}",
        f"DTSTART:{stamp(spec.starts_at)}",
        f"DTEND:{stamp(spec.ends_at)}",
        f"SUMMARY:{escape_text(spec.title)}",
    ]
    if spec.description:
        lines.append(f"DESCRIPTION:{escape_text(spec.description)}")
    if spec.location:
        lines.append(f"LOCATION:{escape_text(spec.location)}")
    if spec.meeting_link:
        lines.append(f"URL:{_CONTROL.sub('', spec.meeting_link).strip()}")
    lines += [
        f"STATUS:{'CANCELLED' if cancelled else 'CONFIRMED'}",
        "TRANSP:OPAQUE",
    ]
    if method != "PUBLISH":
        lines.append(_person("ORGANIZER", spec.organizer, attendee=False))
        lines += [_person("ATTENDEE", who, attendee=True) for who in spec.attendees]
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(fold(line) for line in lines) + "\r\n"
