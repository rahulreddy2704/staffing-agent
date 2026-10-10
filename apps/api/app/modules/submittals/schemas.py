import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.modules.auth.schemas import Email, InviterOut
from app.modules.candidates.models import RateUnit
from app.modules.nudges.schemas import PlacementIn
from app.modules.submissions.models import SubmissionStatus
from app.modules.submissions.schemas import Rate, Subject, SubmissionEmailOut
from app.modules.submittals.models import Delivery, WriteupMode

# The client-facing names of BS5/BS6's statuses (`applied` is "sent" to a client, and
# `vendor_ack` means the client is reviewing).
ClientStatus = Literal[
    "ready", "pending_approval", "sent", "client_reviewing", "interview", "rejected", "placed",
    "withdrawn",
]  # fmt: skip
MovableStatus = Literal["sent", "client_reviewing", "interview", "rejected", "placed"]
QueueFilter = Literal["pending", "sent", "all"]

FitLine = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Fact = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class SubmittalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The rate the agency submits the candidate at (shown to the client).
    rate_submitted: Rate | None = None
    rate_unit: RateUnit | None = None
    # Rebuild a submittal that's already waiting (the approver's edits are kept). Without it,
    # the waiting one is returned unchanged.
    remake: bool = False


class SubmittalEditIn(BaseModel):
    """The approver's edits. A fit line that isn't one of the generated ones must trace to the
    resume or screen. A field left out is unchanged; an empty one is removed."""

    model_config = ConfigDict(extra="forbid")

    fit: list[FitLine] | None = Field(default=None, max_length=6)
    rate: Fact | None = None
    availability: Fact | None = None
    work_auth: Fact | None = None


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery: Delivery
    # The pack's `version` the approver reviewed; approving a changed pack is refused (409).
    version: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    to: Email | None = None
    cc: Email | None = None
    subject: Subject | None = None
    body: Annotated[str, StringConstraints(min_length=1, max_length=20_000)] | None = None

    @model_validator(mode="after")
    def _email_fields(self) -> Self:
        if self.delivery == Delivery.EMAIL and not (self.to and self.subject and self.body):
            raise ValueError("Emailing the client needs a recipient, a subject and a message.")
        return self


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ClientStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: MovableStatus
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    # With `placed`: when the person starts and the rates.
    placement: PlacementIn | None = None


class SubmittalCandidateOut(BaseModel):
    id: uuid.UUID
    full_name: str
    title: str | None


class SubmittalJobOut(BaseModel):
    id: uuid.UUID
    title: str | None
    received_at: datetime
    owner_user_id: uuid.UUID | None


class SubmittalClientOut(BaseModel):
    id: uuid.UUID
    name: str


class EmailDraftOut(BaseModel):
    to: str | None
    subject: str
    body: str
    from_email: str | None


class SubmittalOut(BaseModel):
    # The submission's id: a pack is one per submission.
    id: uuid.UUID
    status: SubmissionStatus
    client_status: ClientStatus
    candidate: SubmittalCandidateOut
    job: SubmittalJobOut
    client: SubmittalClientOut | None
    end_client: str | None
    rate_submitted: Decimal | None
    rate_unit: RateUnit | None
    created_by: InviterOut | None
    created_at: datetime
    status_changed_at: datetime
    # When it went out to the client (BS5's applied_at), and how long after the job came in.
    sent_at: datetime | None
    time_to_submit_seconds: int | None
    approved_at: datetime | None
    approved_by: InviterOut | None
    delivery: Delivery | None
    decision_note: str | None
    mode: WriteupMode
    warning: str | None
    generation_ms: int
    generated_at: datetime
    # A fingerprint of the resume and write-up; approving needs the one that was reviewed.
    version: str
    resume_source: str
    writeup: dict[str, Any]
    blocked: list[dict[str, str]]
    email: SubmissionEmailOut | None
    can_approve: bool
    duplicate_window_days: int | None


class SubmittalDetailOut(SubmittalOut):
    email_draft: EmailDraftOut | None


class SubmittalListOut(BaseModel):
    items: list[SubmittalOut]
    total: int
    pending: int


class SubmittalSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    duplicate_window_days: int = Field(ge=1, le=365)


class SubmittalSettingsOut(BaseModel):
    duplicate_window_days: int
