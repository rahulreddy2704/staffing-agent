import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.candidates.models import RateUnit
from app.modules.nudges.models import (
    FollowUpKind,
    FollowUpStatus,
    PlacementStatus,
    RuleChannel,
    StepStatus,
    Trigger,
)

Line = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=200, pattern=r"^[^\r\n]*$")
]
Rate = Annotated[Decimal, Field(ge=0, le=10_000_000, max_digits=10, decimal_places=2)]


class RuleUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    delay_hours: int | None = Field(default=None, ge=0, le=720)
    max_repeats: int | None = Field(default=None, ge=1, le=5)
    repeat_hours: int | None = Field(default=None, ge=1, le=720)
    channel: RuleChannel | None = None
    subject: Line | None = None
    body: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5_000)] | None = None


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    trigger: Trigger
    enabled: bool
    delay_hours: int
    max_repeats: int
    repeat_hours: int
    channel: RuleChannel
    subject: str | None
    body: str | None
    active_since: datetime
    # From the built-in description of the trigger.
    name: str = ""
    description: str = ""
    delay_label: str = ""
    sends_messages: bool = False
    delay_range: tuple[int, int] = (0, 720)
    repeats_range: tuple[int, int] = (1, 1)
    variables: list[str] = []


class RulesOut(BaseModel):
    items: list[RuleOut]
    variable_help: dict[str, str]


class PreviewIn(BaseModel):
    trigger: Trigger
    channel: RuleChannel = RuleChannel.AUTO
    subject: Line | None = None
    body: str | None = Field(default=None, max_length=5_000)
    job_id: uuid.UUID | None = None


class PreviewText(BaseModel):
    subject: str | None
    body: str


class PreviewOut(BaseModel):
    text: PreviewText | None
    email: PreviewText | None
    problems: list[str]


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


class JobRef(BaseModel):
    id: uuid.UUID
    title: str | None


class FollowUpOut(BaseModel):
    id: uuid.UUID
    kind: FollowUpKind
    status: FollowUpStatus
    candidate: PersonRef
    job: JobRef | None
    submission_id: uuid.UUID | None
    assigned_user_id: uuid.UUID | None
    reason: str
    due_at: datetime
    snoozed_until: datetime | None


class FiredOut(BaseModel):
    """A step that ran today: what the rule did, and to whom."""

    id: uuid.UUID
    trigger: Trigger
    status: StepStatus
    reason: str | None
    candidate: PersonRef
    job: JobRef | None
    fired_at: datetime
    message_id: uuid.UUID | None
    message_status: str | None


class FollowUpsOut(BaseModel):
    tasks: list[FollowUpOut]
    fired_today: list[FiredOut]
    # Open and not snoozed: the sidebar's badge.
    count: int


class CountOut(BaseModel):
    count: int


class SnoozeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: int = Field(ge=1, le=24 * 30)


class DoneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None


class PlacementIn(BaseModel):
    """When the person starts and what they're paid, recorded when a submission is placed."""

    model_config = ConfigDict(extra="forbid")

    start_date: date
    end_date: date | None = None
    bill_rate: Rate | None = None
    pay_rate: Rate | None = None
    rate_unit: RateUnit | None = None
    status: Literal["scheduled", "active", "ended", "cancelled"] | None = None


class PlacementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    submission_id: uuid.UUID
    start_date: date
    end_date: date | None
    bill_rate: Decimal | None
    pay_rate: Decimal | None
    rate_unit: RateUnit | None
    status: PlacementStatus
