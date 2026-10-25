import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.auth.schemas import InviterOut
from app.modules.candidates.models import (
    BenchStatus,
    CandidateStatus,
    RateUnit,
    TaxTerm,
    WorkAuthorization,
)


class BenchConsultantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    title: str | None
    city: str | None
    state: str | None
    skills: list[str]
    years_experience: Decimal | None
    work_authorization: WorkAuthorization | None
    visa_expiry: date | None
    status: CandidateStatus
    bench_status: BenchStatus
    bench_since: date
    days_on_bench: int | None
    target_rate_min: Decimal | None
    target_rate_max: Decimal | None
    target_rate_unit: RateUnit | None
    tax_terms_ok: list[TaxTerm]
    relocation_ok: bool | None
    preferred_locations: list[str]
    remote_only: bool
    marketing_owner: InviterOut | None
    updated_at: datetime


class BenchListOut(BaseModel):
    items: list[BenchConsultantOut]
    total: int
    # Consultants per bench status, with every filter but the status applied.
    counts: dict[BenchStatus, int]


class BenchActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    action: Literal["add", "remove", "set_status", "assign_owner"]
    # add: the starting status (default on_bench). set_status: required.
    bench_status: BenchStatus | None = None
    # assign_owner: the recruiter marketing them, or null to unassign.
    marketing_owner_user_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _needs(self) -> "BenchActionIn":
        if self.action == "set_status" and self.bench_status is None:
            raise ValueError("set_status needs a bench_status")
        if self.action == "assign_owner" and "marketing_owner_user_id" not in self.model_fields_set:
            raise ValueError("assign_owner needs marketing_owner_user_id (null to unassign)")
        return self


class BenchActionOut(BaseModel):
    updated: int
    unchanged: int
    not_found: int


# --- The bench dashboard (BS6) ----------------------------------------------------------------


class OwnerRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    owner_id: uuid.UUID | None
    owner: str
    consultants: int
    average_days: float | None


class PersonRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    submissions: int
    per_day: float


class ConsultantRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    bench_status: BenchStatus
    owner: str | None
    days_on_bench: int | None
    submissions: int
    interviews: int
    last_submitted_at: datetime | None


class SourceRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    requirements: int
    c2c: int
    per_day: float


class DayRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    requirements: int
    c2c: int
    submissions: int


class VendorRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    vendor_id: uuid.UUID
    company: str
    sent: int
    responded: int
    interviews: int
    placements: int
    response_rate: Decimal | None


class DashboardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    days: int
    since: datetime
    generated_at: datetime
    on_bench: int
    by_status: dict[str, int]
    average_days: float | None
    median_days: float | None
    longest_days: int | None
    aging: dict[str, int]
    by_owner: list[OwnerRowOut]
    submissions: int
    submissions_per_day: float
    submissions_per_consultant_per_day: float | None
    by_recruiter: list[PersonRowOut]
    consultants: list[ConsultantRowOut]
    requirements: int
    c2c_requirements: int
    c2c_share: float | None
    by_source: list[SourceRowOut]
    by_day: list[DayRowOut]
    interviews: int
    placements: int
    interview_rate: float | None
    placement_rate: float | None
    quiet: list[ConsultantRowOut]
    vendors: list[VendorRowOut]
    follow_ups_due: int


class NewMatchItem(BaseModel):
    candidate_id: uuid.UUID
    candidate_name: str
    job_title: str | None
    score: int


class NewMatches(BaseModel):
    count: int
    high_score: int  # scored at or above the bar in My day (75)
    items: list[NewMatchItem]


class WaitingReplyItem(BaseModel):
    thread_id: uuid.UUID
    candidate_name: str
    last_inbound_at: datetime | None


class WaitingReplies(BaseModel):
    count: int
    oldest_at: datetime | None
    items: list[WaitingReplyItem]


class QuietVendorItem(BaseModel):
    submission_id: uuid.UUID
    candidate_name: str
    end_client: str | None
    applied_at: datetime | None


class QuietVendors(BaseModel):
    """Sent by you and no reply for 48 hours. Clicking one opens the follow-up."""

    count: int
    items: list[QuietVendorItem]


class MyDayOut(BaseModel):
    target: int  # the agency's daily submission target
    submitted_today: int
    new_matches: NewMatches
    waiting_replies: WaitingReplies
    quiet_vendors: QuietVendors


class TargetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target: int = Field(ge=0, le=50)
