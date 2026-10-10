import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.outreach.models import (
    BlockReason,
    Channel,
    Direction,
    LabelSource,
    MessageKind,
    MessageStatus,
    ReplyLabel,
)

ChannelMode = Literal["auto", "sms", "email"]


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    channel: Channel
    subject: str | None = Field(default=None, max_length=200, pattern=r"^[^\r\n]*$")
    body: str = Field(min_length=1, max_length=5_000)
    is_default: bool = False


class TemplateUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    subject: str | None = Field(default=None, max_length=200, pattern=r"^[^\r\n]*$")
    body: str | None = Field(default=None, min_length=1, max_length=5_000)
    is_default: bool | None = None


class TemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID | None
    name: str
    channel: Channel
    subject: str | None
    body: str
    is_default: bool
    built_in: bool = False


class PreviewIn(BaseModel):
    channel: Channel
    subject: str | None = Field(default=None, max_length=200, pattern=r"^[^\r\n]*$")
    body: str = Field(max_length=5_000)
    job_id: uuid.UUID | None = None


class PreviewOut(BaseModel):
    subject: str | None
    body: str
    problems: list[str]


class SettingsIn(BaseModel):
    sms_number: str | None = Field(default=None, max_length=30)
    postal_address: str | None = Field(default=None, max_length=300)
    quiet_start_hour: int | None = Field(default=None, ge=8, le=12)
    quiet_end_hour: int | None = Field(default=None, ge=17, le=20)
    daily_limit: int | None = Field(default=None, ge=1, le=10)
    weekly_limit: int | None = Field(default=None, ge=1, le=30)


class SettingsOut(BaseModel):
    sms_number: str | None
    postal_address: str | None
    quiet_start_hour: int
    quiet_end_hour: int
    daily_limit: int
    weekly_limit: int
    sms_backend: str
    email_backend: str
    sms_ready: bool
    email_ready: bool
    # How the signed-in recruiter's outreach email goes out: their own mailbox (BS5) or the
    # agency's outreach address under their name.
    email_sender: Literal["mailbox", "platform"]
    email_from: str


class ContactIn(BaseModel):
    channel: ChannelMode = "auto"
    top_n: int = Field(default=20, ge=1, le=50)
    match_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    sms_template_id: uuid.UUID | None = None
    email_template_id: uuid.UUID | None = None
    personalize: bool = True
    dry_run: bool = False


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


class JobRef(BaseModel):
    id: uuid.UUID
    title: str | None


class PlanEntryOut(BaseModel):
    match_id: uuid.UUID
    candidate: PersonRef
    channel: Channel | None
    block_reason: BlockReason | None
    block_text: str | None
    send_after: datetime | None


class PlanCounts(BaseModel):
    sms: int
    email: int
    scheduled: int
    skipped: int


class ContactPlanOut(BaseModel):
    batch_id: uuid.UUID | None
    counts: PlanCounts
    entries: list[PlanEntryOut]


class DraftIn(BaseModel):
    channel: Channel
    template_id: uuid.UUID | None = None
    personalize: bool = True


class DraftOut(BaseModel):
    subject: str | None
    body: str
    personalized: bool


class SendIn(BaseModel):
    channel: Channel
    template_id: uuid.UUID | None = None
    # An edited draft; without it the template is used.
    subject: str | None = Field(default=None, max_length=200, pattern=r"^[^\r\n]*$")
    body: str | None = Field(default=None, max_length=5_000)
    personalize: bool = True


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    thread_id: uuid.UUID
    candidate_id: uuid.UUID | None
    job_id: uuid.UUID | None
    channel: Channel
    direction: Direction
    kind: MessageKind
    status: MessageStatus
    block_reason: BlockReason | None
    subject: str | None
    body: str
    to_address: str
    from_address: str | None
    personalized: bool
    send_after: datetime | None
    sent_at: datetime | None
    delivered_at: datetime | None
    error: str | None
    label: ReplyLabel | None
    label_source: LabelSource | None
    label_confidence: float | None
    label_reason: str | None
    created_at: datetime
    # The follow-up rule that sent it (C9), when it's an automatic nudge.
    nudge: str | None = None


class ThreadOut(BaseModel):
    id: uuid.UUID
    channel: Channel
    address: str
    candidate: PersonRef | None
    job: JobRef | None
    last_message_at: datetime | None
    unread_count: int
    needs_reply: bool
    last_label: ReplyLabel | None
    preview: str | None
    last_direction: Direction | None


class ThreadCounts(BaseModel):
    all: int
    needs_reply: int
    interested: int
    unread: int


class ThreadListOut(BaseModel):
    items: list[ThreadOut]
    total: int
    counts: ThreadCounts


class ThreadDetailOut(BaseModel):
    thread: ThreadOut
    messages: list[MessageOut]
    jobs: list[JobRef]
    opted_out: bool
    reply_block: str | None


class ReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=5_000)
    subject: str | None = Field(default=None, max_length=200, pattern=r"^[^\r\n]*$")


class LabelIn(BaseModel):
    label: ReplyLabel


class JobOutreachRow(BaseModel):
    candidate: PersonRef
    match_id: uuid.UUID | None
    thread_id: uuid.UUID
    channel: Channel
    status: MessageStatus
    block_reason: BlockReason | None
    label: ReplyLabel | None
    last_message_at: datetime
    replies: int


class JobOutreachOut(BaseModel):
    items: list[JobOutreachRow]


class DevSmsIn(BaseModel):
    from_number: str = Field(max_length=30)
    body: str = Field(min_length=1, max_length=1_600)


class UnsubscribeOut(BaseModel):
    agency_name: str
    address: str
    unsubscribed: bool
