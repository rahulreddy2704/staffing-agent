"""How times and interview types read in messages. No database access."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.modules.scheduling.models import InterviewType

TYPE_LABELS = {
    InterviewType.PHONE: "phone interview",
    InterviewType.VIDEO: "video interview",
    InterviewType.ONSITE: "on-site interview",
}


def _clock(moment: datetime) -> str:
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"


def when(starts_at: datetime, zone: str) -> str:
    """ "Tue Oct 14, 2:00 PM CDT" in the interview's zone."""
    local = starts_at.astimezone(ZoneInfo(zone))
    return f"{local:%a %b} {local.day}, {_clock(local)} {local.tzname()}"


def when_range(starts_at: datetime, ends_at: datetime, zone: str) -> str:
    """ "Tue Oct 14, 2:00 PM - 2:30 PM CDT"."""
    first = starts_at.astimezone(ZoneInfo(zone))
    last = ends_at.astimezone(ZoneInfo(zone))
    day = f"{first:%a %b} {first.day}"
    if (first.year, first.month, first.day) != (last.year, last.month, last.day):
        return f"{when(starts_at, zone)} - {when(ends_at, zone)}"
    return f"{day}, {_clock(first)} - {_clock(last)} {first.tzname()}"
