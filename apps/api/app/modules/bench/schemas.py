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
