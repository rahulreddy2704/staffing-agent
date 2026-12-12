"""Per-agency settings of the intake gate (BS8), kept in agencies.settings["bench_gate"].

An agency with no value gets the defaults: observe mode, which blocks nothing (ADR 026).
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.auth.models import Agency

KEY = "bench_gate"


class BenchGateSettings(BaseModel):
    # observe: record every decision, block nothing. enforce: blocked postings never become
    # requirements and never reach the AI parse.
    mode: Literal["observe", "enforce"] = "observe"
    # A posting older than this (posted, or fetched when undated) is stale at intake.
    max_age_hours: int = Field(default=72, ge=1, le=336)
    # Share of the posting's extracted skills a consultant must have (ADR 024).
    skill_overlap_pct: int = Field(default=50, ge=0, le=100)
    # No consultant on the bench or marketing: hold the posting (true) or reject it (false).
    hold_on_empty_bench: bool = True


def load(agency: Agency | None) -> BenchGateSettings:
    raw: dict[str, Any] = ((agency.settings if agency else None) or {}).get(KEY) or {}
    try:
        return BenchGateSettings.model_validate(raw)
    except ValueError:
        return BenchGateSettings()


def store(agency: Agency, settings: BenchGateSettings) -> None:
    # A new dict, so the JSON column is marked changed.
    agency.settings = {**(agency.settings or {}), KEY: settings.model_dump()}
