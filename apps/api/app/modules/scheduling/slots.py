"""The client's proposed times: validating them, and reading a few common pasted formats.

Parsing is rules only (no AI) and never required: a recruiter can always type the times. It
reads one time per line, in these forms, and says which lines it couldn't read:

    2026-10-14 14:00           Oct 14 2pm              Tue Oct 14 at 2:30 PM
    10/14 2pm                  10/14/2026 14:00        Tuesday 2pm (the next Tuesday)
    October 14th, 2-3pm        Tue 10/14 2:00 PM - 3:00 PM      14 Oct 9:30am
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.errors import DomainError

MAX_SLOTS = 10
MIN_LEAD = timedelta(minutes=60)
MAX_AHEAD = timedelta(days=90)

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for name in names
}
_WEEKDAYS = {
    name: number
    for number, names in enumerate(
        (
            ("mon", "monday"),
            ("tue", "tues", "tuesday"),
            ("wed", "wednesday"),
            ("thu", "thur", "thurs", "thursday"),
            ("fri", "friday"),
            ("sat", "saturday"),
            ("sun", "sunday"),
        )
    )
    for name in names
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_WEEKDAY = "|".join(sorted(_WEEKDAYS, key=len, reverse=True))
_ISO = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_US = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")
_MONTH_FIRST = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?![\d:])(?:,?\s+(\d{{4}}))?\b", re.I)
_DAY_FIRST = re.compile(rf"\b(\d{{1,2}})\s+({_MONTH})\.?(?:,?\s+(\d{{4}}))?\b", re.I)
_WEEKDAY_ONLY = re.compile(rf"\b({_WEEKDAY})\b", re.I)
_ORDINAL = re.compile(r"(?<=\d)(st|nd|rd|th)\b", re.I)
_TIME = r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m?\.?"
_RANGE = re.compile(
    rf"(\d{{1,2}})(?::(\d{{2}}))?\s*(?:([ap])\.?m?\.?)?\s*(?:-|–|—|to)\s*{_TIME}", re.I
)
_AMPM = re.compile(_TIME, re.I)
_H24 = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")


@dataclass(frozen=True, slots=True)
class ParsedSlot:
    starts_at: datetime  # naive, in the zone the recruiter named
    source: str


@dataclass(slots=True)
class Parsed:
    slots: list[ParsedSlot] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    # The length the pasted ranges agree on ("2-3pm"), when they all do.
    duration_minutes: int | None = None


def _hour(hour: int, minute: int, meridiem: str | None) -> time | None:
    if minute > 59 or hour > 23:
        return None
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem.lower() == "p" else 0)
    return time(hour, minute)


def _date(line: str, today: date) -> tuple[date, str] | None:
    """The date in the line and the line without it, or None."""
    found = _ISO.search(line)
    year = month = day = None
    if found:
        year, month, day = (int(part) for part in found.groups())
    else:
        found = _DAY_FIRST.search(line)
        if found:
            day, month = int(found.group(1)), _MONTHS[found.group(2).lower()]
            year = int(found.group(3)) if found.group(3) else None
        else:
            found = _MONTH_FIRST.search(line)
            if found:
                month, day = _MONTHS[found.group(1).lower()], int(found.group(2))
                year = int(found.group(3)) if found.group(3) else None
            else:
                found = _US.search(line)
                if found:
                    month, day = int(found.group(1)), int(found.group(2))
                    year = int(found.group(3)) if found.group(3) else None
                    if year is not None and year < 100:
                        year += 2000
    if found:
        rest = line[: found.start()] + " " + line[found.end() :]
        try:
            if year is None:
                year = today.year
                if date(year, month, day) < today:
                    year += 1
            return date(year, month, day), rest
        except ValueError:
            return None
    weekday = _WEEKDAY_ONLY.search(line)
    if weekday:
        ahead = (_WEEKDAYS[weekday.group(1).lower()] - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead), line[: weekday.start()] + " " + line[weekday.end() :]
    return None


def _clock(rest: str) -> tuple[time, int | None] | None:
    """The start time in what is left of the line and, for a range, its length in minutes."""
    ranged = _RANGE.search(rest)
    if ranged:
        h1, m1, a1, h2, m2, a2 = ranged.groups()
        end = _hour(int(h2), int(m2 or 0), a2)
        start = _hour(int(h1), int(m1 or 0), a1 or a2)
        if start and end and start >= end and not a1:
            start = _hour(int(h1), int(m1 or 0), "a" if a2.lower() == "p" else "p")
        if start and end and end > start:
            minutes = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
            return start, minutes
    found = _AMPM.search(rest)
    if found:
        parsed = _hour(int(found.group(1)), int(found.group(2) or 0), found.group(3))
        return (parsed, None) if parsed else None
    found = _H24.search(rest)
    if found:
        return time(int(found.group(1)), int(found.group(2))), None
    if re.search(r"\bnoon\b", rest, re.I):
        return time(12, 0), None
    return None


def parse_text(text: str, today: date) -> Parsed:
    """Read pasted times. `today` is in the zone the times are in."""
    result = Parsed()
    lengths: set[int] = set()
    for raw in re.split(r"[\n;]+", text):
        line = re.sub(r"(?<=\d)T(?=\d)", " ", _ORDINAL.sub("", raw)).strip(" \t-•*·,")
        if not line:
            continue
        dated = _date(line, today)
        clock = _clock(dated[1]) if dated else None
        if dated is None or clock is None:
            result.skipped.append(raw.strip())
            continue
        starts = datetime.combine(dated[0], clock[0])
        if starts not in {slot.starts_at for slot in result.slots}:
            result.slots.append(ParsedSlot(starts, raw.strip()))
        if clock[1]:
            lengths.add(clock[1])
    if len(lengths) == 1:
        result.duration_minutes = lengths.pop()
    return result


# --- validation -----------------------------------------------------------------------------


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001 - ZoneInfo raises several types for a bad name
        raise DomainError(
            f"{name!r} isn't a time zone (use a name like America/Chicago)."
        ) from None


def to_utc(moment: datetime, zone_name: str) -> datetime:
    """A time as UTC: one with an offset is converted; a bare local time is read in the zone,
    and refused when it doesn't exist there (the hour clocks skip in spring)."""
    if moment.tzinfo is not None:
        return moment.astimezone(UTC)
    local = moment.replace(tzinfo=zone(zone_name))
    utc = local.astimezone(UTC)
    if utc.astimezone(zone(zone_name)).replace(tzinfo=None) != moment:
        raise DomainError(f"{moment:%b} {moment.day}, {moment:%H:%M} doesn't exist in {zone_name}.")
    return utc


def normalize(
    starts: list[datetime], zone_name: str, minutes: int, now: datetime
) -> list[tuple[datetime, datetime]]:
    """Validated (start, end) pairs in UTC, earliest first."""
    if not starts:
        raise DomainError("Add at least one time.")
    if len(starts) > MAX_SLOTS:
        raise DomainError(f"Offer at most {MAX_SLOTS} times.")
    utc = sorted({to_utc(moment, zone_name) for moment in starts})
    if len(utc) != len(starts):
        raise DomainError("The same time is listed twice.")
    for moment in utc:
        if moment < now + MIN_LEAD:
            raise DomainError("Every time must be at least an hour from now.")
        if moment > now + MAX_AHEAD:
            raise DomainError("Times can be at most 90 days ahead.")
    delta = timedelta(minutes=minutes)
    return [(moment, moment + delta) for moment in utc]
