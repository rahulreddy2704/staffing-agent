import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.modules.auth.schemas import InviterOut
from app.modules.candidates.models import CandidateStatus, RateUnit, WorkAuthorization
from app.modules.matching.models import (
    ContactChannel,
    MatchResponse,
    MatchStatus,
    Ranker,
    RejectionReason,
    RunStatus,
    RunTrigger,
)


class MatchRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    status: RunStatus
    trigger: RunTrigger
    ranker: Ranker | None
    used_embeddings: bool
    candidates_total: int
    eligible_count: int
    retrieved_count: int
    ranked_count: int
    excluded: dict[str, int]
    timings: dict[str, int]
    warning: str | None
    error: str | None
    prompt_id: str | None
    model: str | None
    created_at: datetime
    completed_at: datetime | None


class MatchCandidateOut(BaseModel):
    """The candidate as a recruiter sees them on a match (not what the ranking saw)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    title: str | None
    city: str | None
    state: str | None
    years_experience: Decimal | None
    work_authorization: WorkAuthorization | None
    rate_expectation: Decimal | None
    rate_unit: RateUnit | None
    status: CandidateStatus
    email: str | None
    phone: str | None
    email_opt_out: bool
    sms_opt_in: bool
    last_contacted_at: datetime | None


class SkillCoverageOut(BaseModel):
    skill: str
    kind: Literal["must", "nice"]
    found: bool
    evidence: Literal["skills", "resume"] | None


class MatchReasonsOut(BaseModel):
    summary: str = ""
    strengths: list[str] = []
    gaps: list[str] = []


class MatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    candidate: MatchCandidateOut
    score: int
    rank: int | None
    scored_by: Ranker
    rules_score: int
    similarity: float | None
    reasons: MatchReasonsOut
    skill_coverage: list[SkillCoverageOut]
    flags: list[str]
    status: MatchStatus
    rejection_reason: RejectionReason | None
    rejection_note: str | None
    decided_by: InviterOut | None
    decided_at: datetime | None
    contacted_at: datetime | None
    contact_channel: ContactChannel | None
    response: MatchResponse | None
    responded_at: datetime | None
    updated_at: datetime
    # Why the candidate is flagged as a ghosting risk for this job (C9), or None.
    ghosting_risk: str | None = None

    @classmethod
    def build(cls, match: Any) -> "MatchOut":
        reasons = {
            k: v for k, v in (match.reasons or {}).items() if k in MatchReasonsOut.model_fields
        }
        return cls.model_validate(match).model_copy(update={"reasons": MatchReasonsOut(**reasons)})


class MatchCounts(BaseModel):
    new: int = 0
    shortlisted: int = 0
    rejected: int = 0
    contacted: int = 0
    applied: int = 0


class MatchListOut(BaseModel):
    # The latest run (it may still be queued while the items are from the one before).
    run: MatchRunOut | None
    # The job's requirements changed after the results were made.
    stale: bool
    counts: MatchCounts
    items: list[MatchOut]
    total: int


Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class MatchUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # "contacted" is set by POST /matches/{id}/contacted, "applied" by a submission (BS5).
    status: Literal[MatchStatus.NEW, MatchStatus.SHORTLISTED, MatchStatus.REJECTED]
    rejection_reason: RejectionReason | None = None
    rejection_note: Note | None = None


class MatchContactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: ContactChannel
