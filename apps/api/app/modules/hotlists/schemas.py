import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.modules.auth.schemas import InviterOut
from app.modules.candidates.models import BenchStatus, RateUnit, WorkAuthorization
from app.modules.hotlists.models import HotlistTrigger, ItemStatus
from app.modules.jobs.models import EmploymentType, JobKind, JobStatus, RemoteType
from app.modules.matching.models import Ranker, RejectionReason, RunStatus
from app.modules.matching.schemas import MatchReasonsOut, SkillCoverageOut


class HotlistRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    candidate_id: uuid.UUID
    batch_id: uuid.UUID
    status: RunStatus
    trigger: HotlistTrigger
    ranker: Ranker | None
    used_embeddings: bool
    jobs_total: int
    eligible_count: int
    ranked_count: int
    excluded: dict[str, int]
    timings: dict[str, int]
    warning: str | None
    error: str | None
    prompt_id: str | None
    model: str | None
    created_at: datetime
    completed_at: datetime | None


class HotlistBatchOut(BaseModel):
    batch_id: uuid.UUID
    queued: int


class HotlistClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class HotlistVendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company: str


class HotlistJobOut(BaseModel):
    """The job as a recruiter sees it on a hotlist, with BS2's requirement fields."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    status: JobStatus
    city: str | None
    state: str | None
    remote_type: RemoteType | None
    employment_type: EmploymentType | None
    bill_rate: Decimal | None
    pay_rate_min: Decimal | None
    pay_rate_max: Decimal | None
    rate_unit: RateUnit | None
    work_auth_allowed: list[WorkAuthorization]
    c2c_allowed: bool | None
    received_at: datetime
    client: HotlistClientOut | None
    kind: JobKind
    work_auth_blocked: list[WorkAuthorization]
    tax_terms: list[str]
    posted_at: datetime | None
    expires_at: datetime | None
    posting_url: str | None
    end_client: str | None
    vendor: HotlistVendorOut | None


class HotlistItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    candidate_id: uuid.UUID
    job: HotlistJobOut
    score: int
    rank: int | None
    scored_by: Ranker
    rules_score: int
    similarity: float | None
    reasons: MatchReasonsOut
    skill_coverage: list[SkillCoverageOut]
    flags: list[str]
    first_ranked_at: datetime
    status: ItemStatus
    rejection_reason: RejectionReason | None
    rejection_note: str | None
    decided_by: InviterOut | None
    decided_at: datetime | None
    updated_at: datetime

    @classmethod
    def build(cls, item: Any) -> "HotlistItemOut":
        reasons = {
            k: v for k, v in (item.reasons or {}).items() if k in MatchReasonsOut.model_fields
        }
        return cls.model_validate(item).model_copy(update={"reasons": MatchReasonsOut(**reasons)})


class HotlistCounts(BaseModel):
    new: int = 0
    shortlisted: int = 0
    rejected: int = 0


class HotlistConsultantOut(BaseModel):
    """The consultant a hotlist is for (bench fields a recruiter scans)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    title: str | None
    city: str | None
    state: str | None
    work_authorization: WorkAuthorization | None
    bench_status: BenchStatus | None
    bench_since: date | None
    days_on_bench: int | None
    target_rate_min: Decimal | None
    target_rate_max: Decimal | None
    target_rate_unit: RateUnit | None
    tax_terms_ok: list[str]
    remote_only: bool
    marketing_owner: InviterOut | None = None


class HotlistOut(BaseModel):
    consultant: HotlistConsultantOut
    # The latest run (it may still be queued while the items are from the one before).
    run: HotlistRunOut | None
    # The consultant's profile or bench terms changed after the list was made.
    stale: bool
    counts: HotlistCounts
    items: list[HotlistItemOut]
    total: int


class HotlistSummaryOut(BaseModel):
    consultant: HotlistConsultantOut
    run: HotlistRunOut | None
    counts: HotlistCounts
    top: list[HotlistItemOut]


class HotlistOverviewOut(BaseModel):
    items: list[HotlistSummaryOut]
    total: int
    # Some hotlist is queued to refresh (a new-jobs batch may still be waiting out its delay).
    refreshing: bool


Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class HotlistItemUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[ItemStatus.NEW, ItemStatus.SHORTLISTED, ItemStatus.REJECTED]
    rejection_reason: RejectionReason | None = None
    rejection_note: Note | None = None
