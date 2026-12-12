import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.modules.auth.schemas import Email, InviterOut
from app.modules.candidates.models import BenchStatus, RateUnit, WorkAuthorization
from app.modules.candidates.schemas import ShortText
from app.modules.nudges.schemas import PlacementIn
from app.modules.submissions.models import (
    AppliedVia,
    ApplyMethod,
    EmailStatus,
    ResumeKind,
    SubmissionStatus,
)


def one_line(value: str) -> str:
    """Email headers: no line breaks or other control characters (header injection)."""
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("must be a single line of text")
    return value


Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Rate = Annotated[Decimal, Field(ge=0, le=10_000_000, max_digits=10, decimal_places=2)]
Subject = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=300),
    AfterValidator(one_line),
]


class ApplyIn(BaseModel):
    """Details the recruiter confirms or fills in when applying. Anything the requirement
    already says (end client, vendor contact) is used when these are left out."""

    model_config = ConfigDict(extra="forbid")

    end_client: ShortText | None = None
    vendor_contact_email: Email | None = None
    rate_submitted: Rate | None = None
    rate_unit: RateUnit | None = None
    # The consultant agreed to be represented for this role (right to represent).
    rtr_confirmed: bool = False
    note: Note | None = None


class AppliedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Note | None = None


class WithdrawIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class StatusIn(BaseModel):
    """A tracker move after the profile went out (vendor acknowledged, interview, ...)."""

    model_config = ConfigDict(extra="forbid")

    status: SubmissionStatus
    note: Note | None = None
    # With `placed`: when the person starts and the rates (C9's start-day rules count from it).
    placement: PlacementIn | None = None


class EmailSendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to: Email
    cc: Email | None = None
    subject: Subject
    body: Annotated[str, StringConstraints(min_length=1, max_length=20_000)]


class SubmissionCandidateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    title: str | None
    work_authorization: WorkAuthorization | None
    is_bench: bool
    bench_status: BenchStatus | None


class SubmissionJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None


class SubmissionEmailOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    to_email: str
    cc_email: str | None
    subject: str
    status: EmailStatus
    resume_kind: ResumeKind | None
    attachment_name: str | None
    error: str | None
    sent_at: datetime | None
    created_at: datetime


class SubmissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    candidate: SubmissionCandidateOut
    job: SubmissionJobOut
    vendor_id: uuid.UUID | None
    tailored_resume_id: uuid.UUID | None
    end_client: str | None
    method: ApplyMethod
    posting_url: str | None
    vendor_contact_email: str | None
    rate_submitted: Decimal | None
    rate_unit: RateUnit | None
    rtr_confirmed_at: datetime | None
    status: SubmissionStatus
    status_changed_at: datetime
    applied_at: datetime | None
    applied_by: InviterOut | None
    applied_via: AppliedVia | None
    note: str | None
    created_at: datetime
    # When it first reached each stage, and the latest follow-up (BS6).
    vendor_responded_at: datetime | None
    interviewed_at: datetime | None
    placed_at: datetime | None
    followed_up_at: datetime | None
    # The latest vendor email, if one was sent or is being sent.
    email: SubmissionEmailOut | None = None


class SubmissionListOut(BaseModel):
    items: list[SubmissionOut]
    total: int


class BoardVendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company: str


class BoardItemOut(SubmissionOut):
    vendor: BoardVendorOut | None = None
    # Still applied with no news for 48 hours: the card asks for a follow-up.
    follow_up_due: bool = False


class BoardOut(BaseModel):
    items: list[BoardItemOut]
    total: int
    # Per status, for the other filters (the column headers).
    counts: dict[str, int]
    follow_ups_due: int


class FollowUpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Note | None = None


class ApplyTargetOut(BaseModel):
    method: ApplyMethod
    url: str | None
    site: str | None
    label: str


class ApplyResumeOut(BaseModel):
    kind: ResumeKind
    # The consultant's own file name; a tailored resume is named when it's downloaded.
    filename: str | None
    download_url: str


class EmailDraftOut(BaseModel):
    to: str | None
    subject: str
    body: str
    # Where it will be sent from; null until the recruiter connects their mailbox.
    from_email: str | None


class ReadinessOut(BaseModel):
    status: str
    blocking: list[str]


class ApplyOut(BaseModel):
    submission: SubmissionOut
    target: ApplyTargetOut
    resume: ApplyResumeOut | None
    email_draft: EmailDraftOut | None
    # BS4's verification; null when it hasn't run.
    readiness: ReadinessOut | None


class TrustEventOut(BaseModel):
    action: str
    occurred_at: datetime
    actor: str
    # The recorded facts this event carries (see trust.py); empty for most events.
    detail: dict[str, object]


class TrustOut(BaseModel):
    """Who sent what, from what source, after which checks. Read from the audit log."""

    submission_id: uuid.UUID
    sent: bool
    sent_at: datetime | None
    sent_by: str | None
    via: AppliedVia | None
    source: str | None
    # passed / overridden / failed / not_verified, as BS4 reported when it went out. Null for
    # sends from before this was recorded, or for one not sent yet.
    verification: str | None
    # "clear" when rule 18 passed at send time. Null when not recorded.
    duplicate_check: str | None
    events: list[TrustEventOut]
