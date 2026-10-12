import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

from app.modules.auth.schemas import Email, PersonName
from app.modules.scheduling import agency_settings
from app.modules.scheduling.models import (
    CalendarProviderName,
    InterviewStatus,
    InterviewType,
    NoticeKind,
    NoticeStatus,
    OfferStatus,
    Party,
    SlotStatus,
)

Text500 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Zone = Annotated[str, AfterValidator(agency_settings.valid_zone)]
ChannelChoice = Literal["auto", "sms", "email"]
Outcome = Literal["completed", "candidate_no_show", "client_no_show"]
InterviewView = Literal["upcoming", "past"]


def _http_url(value: str) -> str:
    value = value.strip()
    if not value.lower().startswith(("http://", "https://")) or " " in value:
        raise ValueError("must be a web link starting with https://")
    return value


MeetingLink = Annotated[str, StringConstraints(max_length=2000), AfterValidator(_http_url)]


class SlotIn(BaseModel):
    # A time with an offset is taken as given; one without is read in the offer's zone.
    starts_at: datetime


class OfferIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: uuid.UUID
    slots: Annotated[list[SlotIn], Field(min_length=1, max_length=10)]
    timezone: Zone | None = None
    duration_minutes: Annotated[int, Field(ge=15, le=480)] = 30
    interview_type: InterviewType
    meeting_link: MeetingLink | None = None
    location: Text500 | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    client_contact_name: PersonName | None = None
    client_contact_email: Email | None = None
    channel: ChannelChoice = "auto"

    @field_validator("location", "notes", mode="after")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value or None


class ParseSlotsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(min_length=1, max_length=5000)]
    timezone: Zone | None = None


class ParsedSlotOut(BaseModel):
    # Local date and time in `timezone`, as the browser's datetime-local box takes it.
    starts_at: str
    source: str


class ParsedSlotsOut(BaseModel):
    timezone: str
    slots: list[ParsedSlotOut]
    skipped: list[str]
    duration_minutes: int | None


class RescheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    starts_at: datetime
    timezone: Zone | None = None
    duration_minutes: Annotated[int, Field(ge=15, le=480)] | None = None
    location: Text500 | None = None
    meeting_link: MeetingLink | None = None


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Text500 | None = None
    # Put the time back on the offer so the candidate (or another) can pick it again. Turn off
    # when the client took the time back.
    reoffer: bool = True


class OutcomeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Outcome


class SchedulingSettingsIn(BaseModel):
    """Only the settings sent are changed."""

    model_config = ConfigDict(extra="forbid")

    default_timezone: Zone | None = None
    reminder_24h: bool | None = None
    reminder_1h: bool | None = None
    remind_client: bool | None = None
    link_days: Annotated[int, Field(ge=1, le=30)] | None = None
    candidate_cutoff_hours: Annotated[int, Field(ge=0, le=168)] | None = None
    no_show_flag_count: Annotated[int, Field(ge=1, le=10)] | None = None


class SchedulingSettingsOut(BaseModel):
    default_timezone: str
    reminder_24h: bool
    reminder_1h: bool
    remind_client: bool
    link_days: int
    candidate_cutoff_hours: int
    no_show_flag_count: int


class ConnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: CalendarProviderName


class ConnectOut(BaseModel):
    authorization_url: str


class ConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: CalendarProviderName
    account_email: str | None
    status: Literal["connected", "error"]
    last_error: str | None
    last_used_at: datetime | None
    updated_at: datetime


class CalendarStatusOut(BaseModel):
    # Providers this installation has OAuth credentials for.
    configured: list[CalendarProviderName]
    connection: ConnectionOut | None
    default_timezone: str


# --- what the recruiter sees ----------------------------------------------------------------


class PersonRef(BaseModel):
    id: uuid.UUID
    name: str


class CandidateRef(BaseModel):
    id: uuid.UUID
    full_name: str


class JobRef(BaseModel):
    id: uuid.UUID
    title: str | None


class ClientRef(BaseModel):
    id: uuid.UUID
    name: str


class SlotOut(BaseModel):
    id: uuid.UUID
    starts_at: datetime
    ends_at: datetime
    status: SlotStatus
    # Open now: not taken, not past, and not taken by another candidate for the same job.
    available: bool


class LinkOut(BaseModel):
    sent: bool
    channel: Literal["sms", "email"] | None
    block_reason: str | None
    # In words, for the recruiter.
    block_text: str | None


class OfferOut(BaseModel):
    id: uuid.UUID
    submission_id: uuid.UUID
    status: OfferStatus
    candidate: CandidateRef
    job: JobRef
    interview_type: InterviewType
    duration_minutes: int
    timezone: str
    meeting_link: str | None
    location: str | None
    notes: str | None
    client_contact_name: str | None
    client_contact_email: str | None
    expires_at: datetime
    created_at: datetime
    created_by: PersonRef | None
    link: LinkOut
    other_times_requested_at: datetime | None
    other_times_note: str | None
    slots: list[SlotOut]


class NoticeOut(BaseModel):
    kind: NoticeKind
    audience: Party
    channel: Literal["sms", "email"]
    address: str | None
    sequence: int
    status: NoticeStatus
    detail: str | None
    sent_at: datetime | None


class CandidateStatsOut(BaseModel):
    completed: int
    no_shows: int
    cancelled: int
    # Enough candidate no-shows lately that nudges should treat them as at risk of ghosting.
    ghosting: bool


class InterviewOut(BaseModel):
    id: uuid.UUID
    submission_id: uuid.UUID
    offer_id: uuid.UUID | None
    status: InterviewStatus
    interview_type: InterviewType
    starts_at: datetime
    ends_at: datetime
    timezone: str
    location: str | None
    meeting_link: str | None
    notes: str | None
    client_contact_name: str | None
    client_contact_email: str | None
    candidate: CandidateRef
    job: JobRef
    client: ClientRef | None
    recruiter: PersonRef
    booked_by: Party
    cancelled_by: Party | None
    cancel_reason: str | None
    sequence: int
    calendar_provider: str | None
    calendar_synced: bool
    calendar_error: str | None
    # The time passed and nobody recorded how it went.
    awaiting_outcome: bool
    candidate_stats: CandidateStatsOut
    created_at: datetime


class InterviewDetailOut(InterviewOut):
    notices: list[NoticeOut]


class InterviewCountsOut(BaseModel):
    upcoming: int
    needs_scheduling: int
    past: int


class InterviewListOut(BaseModel):
    items: list[InterviewOut]
    total: int
    counts: InterviewCountsOut


NeedsReason = Literal[
    "no_times",
    "awaiting_candidate",
    "other_times_requested",
    "offer_expired",
    "link_not_sent",
]


class NeedsSchedulingOut(BaseModel):
    submission_id: uuid.UUID
    candidate: CandidateRef
    job: JobRef
    client: ClientRef | None
    reason: NeedsReason
    since: datetime
    offer: OfferOut | None


class NeedsSchedulingListOut(BaseModel):
    items: list[NeedsSchedulingOut]


class RecruiterStatsOut(BaseModel):
    recruiter: PersonRef
    scheduled: int
    completed: int
    candidate_no_shows: int
    client_no_shows: int
    cancelled: int


class GhostingOut(BaseModel):
    candidate: CandidateRef
    no_shows: int


class StatsOut(BaseModel):
    since: datetime
    recruiters: list[RecruiterStatsOut]
    ghosting: list[GhostingOut]


# --- what the candidate sees (the public page) -----------------------------------------------


class PickIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot_id: uuid.UUID


class OtherTimesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Text500 | None = None


class PublicCancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Text500 | None = None


class PublicSlotOut(BaseModel):
    id: uuid.UUID
    starts_at: datetime
    ends_at: datetime


class PublicBookingOut(BaseModel):
    starts_at: datetime
    ends_at: datetime
    interview_type: InterviewType
    location: str | None
    meeting_link: str | None
    # Reschedule and cancel stay open until this moment (the agency's cutoff).
    can_change_until: datetime | None
    can_change: bool


class PublicOut(BaseModel):
    """What the candidate sees at /i/[token]: no client name, rates or recruiter notes."""

    agency_name: str
    candidate_first_name: str
    job_title: str
    # open: pick a time. booked: see it, change it. expired / cancelled: ask the recruiter.
    status: Literal["open", "booked", "expired", "cancelled"]
    interview_type: InterviewType
    duration_minutes: int
    timezone: str
    expires_at: datetime
    slots: list[PublicSlotOut]
    booking: PublicBookingOut | None
    other_times_requested: bool
    cutoff_hours: int
