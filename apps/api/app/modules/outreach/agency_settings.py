"""Per-agency outreach settings, kept in agencies.settings["outreach"] (the SMS number is its
own column, because inbound texts are routed by it)."""

from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.modules.auth.models import Agency

KEY = "outreach"


class OutreachSettings(BaseModel):
    # Printed in every outreach email (CAN-SPAM). Email outreach is off until it's set.
    postal_address: str | None = Field(default=None, max_length=300)
    # Texts go out from start to end hour in the candidate's time zone. 8 am to 8 pm is the
    # strictest state rule (Florida, Oklahoma and others) and the federal TCPA window is 8 am
    # to 9 pm, so an agency can narrow the window but never widen it past 8 am to 8 pm.
    quiet_start_hour: int = Field(default=8, ge=8, le=12)
    quiet_end_hour: int = Field(default=20, ge=17, le=20)
    # Messages we start per candidate (replies don't count).
    daily_limit: int = Field(default=2, ge=1, le=10)
    weekly_limit: int = Field(default=4, ge=1, le=30)

    @model_validator(mode="after")
    def _limits(self) -> "OutreachSettings":
        if self.weekly_limit < self.daily_limit:
            raise ValueError("The weekly limit can't be lower than the daily limit.")
        return self


def load(agency: Agency) -> OutreachSettings:
    raw: dict[str, Any] = (agency.settings or {}).get(KEY) or {}
    try:
        return OutreachSettings.model_validate(raw)
    except ValueError:
        return OutreachSettings()


def store(agency: Agency, settings: OutreachSettings) -> None:
    # A new dict, so SQLAlchemy sees the JSONB change.
    agency.settings = {**(agency.settings or {}), KEY: settings.model_dump()}
