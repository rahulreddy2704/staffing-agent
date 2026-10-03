"""Per-agency pre-screen settings, kept in agencies.settings["prescreen"]."""

from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.modules.auth.models import Agency

KEY = "prescreen"
MAX_QUESTIONS = 5


class PrescreenSettings(BaseModel):
    # Send the link automatically when a reply is labelled `interested`.
    auto_send: bool = True
    # The agency's own questions, asked after the standard ones (not scored).
    questions: list[str] = Field(default_factory=list, max_length=MAX_QUESTIONS)
    # A rate this far above the job's max (in percent) closes the screen.
    rate_tolerance_pct: int = Field(default=15, ge=0, le=100)
    knockout_no_work_auth: bool = True
    knockout_sponsorship: bool = False
    link_days: int = Field(default=7, ge=1, le=30)

    @field_validator("questions")
    @classmethod
    def _questions(cls, value: list[str]) -> list[str]:
        cleaned = [" ".join(question.split()) for question in value]
        if any(len(question) > 300 for question in cleaned):
            raise ValueError("Keep each question under 300 characters.")
        return [question for question in cleaned if question]


def load(agency: Agency) -> PrescreenSettings:
    raw: dict[str, Any] = (agency.settings or {}).get(KEY) or {}
    try:
        return PrescreenSettings.model_validate(raw)
    except ValueError:
        return PrescreenSettings()


def store(agency: Agency, settings: PrescreenSettings) -> None:
    # A new dict, so SQLAlchemy sees the JSONB change.
    agency.settings = {**(agency.settings or {}), KEY: settings.model_dump()}
