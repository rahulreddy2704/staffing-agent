import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.modules.prescreen.models import PrescreenStatus, TurnRole


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=1_000)


class PublicTurnOut(BaseModel):
    role: TurnRole
    body: str


class PublicScreenOut(BaseModel):
    """What the candidate sees: no score, flags or summary."""

    agency_name: str
    job_title: str
    status: PrescreenStatus
    turns: list[PublicTurnOut]
    options: list[str]
    answered: int
    total: int
    expires_at: datetime


class PrescreenSettingsIn(BaseModel):
    auto_send: bool | None = None
    questions: list[str] | None = Field(default=None, max_length=5)
    rate_tolerance_pct: int | None = Field(default=None, ge=0, le=100)
    knockout_no_work_auth: bool | None = None
    knockout_sponsorship: bool | None = None
    link_days: int | None = Field(default=None, ge=1, le=30)


class PrescreenSettingsOut(BaseModel):
    auto_send: bool
    questions: list[str]
    rate_tolerance_pct: int
    knockout_no_work_auth: bool
    knockout_sponsorship: bool
    link_days: int


class CandidateRef(BaseModel):
    id: uuid.UUID
    full_name: str


class PrescreenOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    candidate: CandidateRef
    status: PrescreenStatus
    fit_score: int | None
    summary: list[str]
    red_flags: list[str]
    knockouts: list[str]
    block_reason: str | None
    answered: int
    total: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    expires_at: datetime


class AnswerOut(BaseModel):
    key: str
    kind: str
    question: str
    skill: str | None
    answer: str | None
    value: Any
    rating: int | None
    follow_ups: int


class TurnOut(BaseModel):
    role: TurnRole
    body: str
    created_at: datetime


class PrescreenDetailOut(PrescreenOut):
    job_title: str | None
    answers: list[AnswerOut]
    turns: list[TurnOut]
    prompt_id: str | None
