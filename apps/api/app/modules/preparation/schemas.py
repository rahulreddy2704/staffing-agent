import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.auth.schemas import InviterOut
from app.modules.candidates.models import BenchStatus, WorkAuthorization
from app.modules.jobs.models import JobStatus
from app.modules.preparation.models import RtrMethod, TailoringMode, TailoringStatus

Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)]
PieceId = Annotated[str, StringConstraints(pattern=r"^(?:s|r|p)\d+(?:b\d+|env)?$", max_length=20)]


class CheckOut(BaseModel):
    name: str
    label: str
    status: Literal["passed", "failed", "unknown"]
    detail: str


People = Mapping[uuid.UUID, Any]


def _person(people: People, user_id: uuid.UUID | None) -> InviterOut | None:
    user = people.get(user_id) if user_id else None
    return InviterOut.model_validate(user) if user is not None else None


class VerificationOut(BaseModel):
    id: uuid.UUID
    checks: list[CheckOut]
    passed_all: bool
    overridden_by: InviterOut | None
    override_reason: str | None
    overridden_at: datetime | None
    overridden_checks: list[str]
    created_at: datetime

    @classmethod
    def build(cls, verification: Any, people: People) -> "VerificationOut":
        return cls(
            id=verification.id,
            checks=[CheckOut(**check) for check in verification.checks],
            passed_all=verification.passed_all,
            overridden_by=_person(people, verification.overridden_by_user_id),
            override_reason=verification.override_reason,
            overridden_at=verification.overridden_at,
            overridden_checks=list(verification.overridden_checks or []),
            created_at=verification.created_at,
        )


class TailoredResumeOut(BaseModel):
    id: uuid.UUID
    candidate_id: uuid.UUID
    job_id: uuid.UUID
    base_resume_id: uuid.UUID
    status: TailoringStatus
    mode: TailoringMode | None
    content: dict[str, Any]
    diff: dict[str, Any]
    blocked: list[dict[str, str]]
    warning: str | None
    error: str | None
    prompt_id: str | None
    model: str | None
    approved_by: InviterOut | None
    approved_at: datetime | None
    edited_at: datetime | None
    created_at: datetime
    # The candidate has a newer resume than the one this was tailored from.
    stale: bool = False

    @classmethod
    def build(
        cls, tailored: Any, people: People, *, current_resume_id: uuid.UUID | None = None
    ) -> "TailoredResumeOut":
        fields = {name: getattr(tailored, name) for name in cls.model_fields if name not in
                  ("approved_by", "stale")}  # fmt: skip
        return cls(
            **fields,
            approved_by=_person(people, tailored.approved_by_user_id),
            stale=current_resume_id is not None and current_resume_id != tailored.base_resume_id,
        )


class RtrOut(BaseModel):
    method: RtrMethod
    note: str | None
    confirmed_by: InviterOut | None
    confirmed_at: datetime

    @classmethod
    def build(cls, rtr: Any, people: People) -> "RtrOut":
        return cls(
            method=rtr.method,
            note=rtr.note,
            confirmed_by=_person(people, rtr.confirmed_by_user_id),
            confirmed_at=rtr.confirmed_at,
        )


class PreparationCandidateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    title: str | None
    work_authorization: WorkAuthorization | None
    is_bench: bool
    bench_status: BenchStatus | None
    days_on_bench: int | None


class PreparationJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    status: JobStatus


class BaseResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    version: int | None
    created_at: datetime


class ReadinessOut(BaseModel):
    status: Literal["passed", "overridden", "failed", "not_verified"]
    blocking: list[str]
    tailored_resume_id: uuid.UUID | None


class PreparationOut(BaseModel):
    candidate: PreparationCandidateOut
    job: PreparationJobOut
    base_resume: BaseResumeOut | None
    tailored_resume: TailoredResumeOut | None
    verification: VerificationOut | None
    rtr: RtrOut | None
    readiness: ReadinessOut

    @classmethod
    def build(cls, prep: Any, people: People) -> "PreparationOut":
        resume_id = prep.base_resume.id if prep.base_resume else None
        return cls(
            candidate=PreparationCandidateOut.model_validate(prep.candidate),
            job=PreparationJobOut.model_validate(prep.job),
            base_resume=BaseResumeOut.model_validate(prep.base_resume)
            if prep.base_resume
            else None,
            tailored_resume=(
                TailoredResumeOut.build(prep.tailored, people, current_resume_id=resume_id)
                if prep.tailored
                else None
            ),
            verification=(
                VerificationOut.build(prep.verification, people) if prep.verification else None
            ),
            rtr=RtrOut.build(prep.rtr, people) if prep.rtr else None,
            readiness=ReadinessOut(
                status=prep.readiness.status,
                blocking=prep.readiness.blocking,
                tailored_resume_id=prep.readiness.tailored_resume_id,
            ),
        )


class BulletEditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: PieceId
    # Null (or the original wording) puts the original back.
    text: Line | None


class TailoredResumeUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] | None = None
    skills: (
        Annotated[list[Annotated[str, StringConstraints(max_length=100)]], Field(max_length=200)]
        | None
    ) = None
    bullets: Annotated[list[BulletEditIn], Field(max_length=200)] | None = None
    hidden: Annotated[list[PieceId], Field(max_length=300)] | None = None


class OverrideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]


class RtrIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: RtrMethod
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
