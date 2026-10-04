"""Per-agency submittal settings, kept in agencies.settings["submittal"]."""

from typing import Any

from pydantic import BaseModel, Field

from app.modules.auth.models import Agency

KEY = "submittal"


class SubmittalSettings(BaseModel):
    # The same candidate can't go to the same client again within this many days.
    duplicate_window_days: int = Field(default=30, ge=1, le=365)


def load(agency: Agency) -> SubmittalSettings:
    raw: dict[str, Any] = (agency.settings or {}).get(KEY) or {}
    try:
        return SubmittalSettings.model_validate(raw)
    except ValueError:
        return SubmittalSettings()


def store(agency: Agency, settings: SubmittalSettings) -> None:
    # A new dict, so SQLAlchemy sees the JSONB change.
    agency.settings = {**(agency.settings or {}), KEY: settings.model_dump()}
