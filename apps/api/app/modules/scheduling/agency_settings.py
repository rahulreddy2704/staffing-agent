"""Per-agency scheduling settings, kept in agencies.settings["scheduling"]."""

from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from app.modules.auth.models import Agency

KEY = "scheduling"


def valid_zone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ValueError(f"{name!r} isn't a time zone (use a name like America/Chicago).") from None
    return name


class SchedulingSettings(BaseModel):
    # The zone new slot lists start in.
    default_timezone: str = "America/New_York"
    reminder_24h: bool = True
    reminder_1h: bool = True
    # The client contact gets the reminders too.
    remind_client: bool = True
    # How long a pick-a-time link works.
    link_days: int = Field(default=7, ge=1, le=30)
    # A candidate can reschedule or cancel from the link until this many hours before the start.
    candidate_cutoff_hours: int = Field(default=24, ge=0, le=168)
    # Candidate no-shows in the last 180 days that raise the ghosting flag.
    no_show_flag_count: int = Field(default=2, ge=1, le=10)

    @field_validator("default_timezone")
    @classmethod
    def _zone(cls, value: str) -> str:
        return valid_zone(value)


def load(agency: Agency) -> SchedulingSettings:
    raw: dict[str, Any] = (agency.settings or {}).get(KEY) or {}
    try:
        return SchedulingSettings.model_validate(raw)
    except ValueError:
        return SchedulingSettings()


def store(agency: Agency, settings: SchedulingSettings) -> None:
    # A new dict, so SQLAlchemy sees the JSONB change.
    agency.settings = {**(agency.settings or {}), KEY: settings.model_dump()}
