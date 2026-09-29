"""Prepare & verify (BS4): a consultant's resume tailored for one requirement, the automatic
checklist run before Apply, and the recruiter's right-to-represent (RTR) confirmation."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, Enum, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.candidates.models import Candidate, CandidateResume
    from app.modules.jobs.models import JobOrder


class TailoringStatus(StrEnum):
    GENERATING = "generating"
    DRAFT = "draft"
    APPROVED = "approved"
    FAILED = "failed"


class TailoringMode(StrEnum):
    # Claude reworded the summary and bullets (every rewrite traced to the base resume).
    AI = "ai"
    # Base resume reordered only: must-have skills and bullets first, wording unchanged.
    RULES = "rules"


class RtrMethod(StrEnum):
    EMAIL = "email"
    PHONE = "phone"
    TEXT = "text"
    SIGNED_DOCUMENT = "signed_document"
    OTHER = "other"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class TailoredResume(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One tailoring of a candidate's base resume for one job. The newest one for the pair is
    the one the panel shows; an approved one is frozen (edits need a new tailoring)."""

    __tablename__ = "tailored_resumes"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_tailored_resumes_agency_id_id"),
        same_agency_fk("tailored_resumes", "candidate_id", "candidates"),
        same_agency_fk("tailored_resumes", "job_id", "job_orders"),
        same_agency_fk("tailored_resumes", "base_resume_id", "candidate_resumes"),
        same_agency_fk("tailored_resumes", "created_by_user_id", "users"),
        same_agency_fk("tailored_resumes", "approved_by_user_id", "users"),
        CheckConstraint(
            "(status = 'approved') = (approved_at IS NOT NULL)", name="approved_has_time"
        ),
        Index(
            "ix_tailored_resumes_agency_pair_created",
            "agency_id",
            "candidate_id",
            "job_id",
            "created_at",
        ),
    )

    candidate_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    # The parsed resume version everything traces back to.
    base_resume_id: Mapped[uuid.UUID]
    status: Mapped[TailoringStatus] = mapped_column(
        _enum(TailoringStatus, "tailoring_status", 20),
        default=TailoringStatus.GENERATING,
        server_default=TailoringStatus.GENERATING.value,
    )
    mode: Mapped[TailoringMode | None] = mapped_column(_enum(TailoringMode, "tailoring_mode", 10))
    # The tailored document (see tailoring.py): header, summary, skills, experience, projects,
    # education, certifications. Empty until generated.
    content: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    # What changed against the base resume, each change with its source.
    diff: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    # Rewrites refused because they didn't trace to the base resume:
    # [{"where": "r0b1", "text": "...", "reason": "Adds \"Kafka\", which isn't in the resume."}]
    blocked: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # Shown in the panel, e.g. "AI tailoring is off, so the resume was only reordered."
    warning: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(String(500))
    prompt_id: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    created_by_user_id: Mapped[uuid.UUID | None]
    edited_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[uuid.UUID | None]
    approved_at: Mapped[datetime | None]

    candidate: Mapped["Candidate"] = relationship(
        primaryjoin="TailoredResume.candidate_id == Candidate.id",
        foreign_keys="TailoredResume.candidate_id",
        lazy="raise",
    )
    job: Mapped["JobOrder"] = relationship(
        primaryjoin="TailoredResume.job_id == JobOrder.id",
        foreign_keys="TailoredResume.job_id",
        lazy="raise",
    )
    base_resume: Mapped["CandidateResume"] = relationship(
        primaryjoin="TailoredResume.base_resume_id == CandidateResume.id",
        foreign_keys="TailoredResume.base_resume_id",
        lazy="raise",
    )
    approved_by: Mapped["User | None"] = relationship(
        primaryjoin="TailoredResume.approved_by_user_id == User.id",
        foreign_keys="TailoredResume.approved_by_user_id",
        lazy="raise",
    )


class Verification(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One run of the checklist for a candidate and a job. A failed check blocks Apply unless
    a recruiter overrides it with a reason; the override covers exactly the failures listed
    in overridden_checks (a check that later fails differently isn't covered)."""

    __tablename__ = "verifications"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_verifications_agency_id_id"),
        same_agency_fk("verifications", "candidate_id", "candidates"),
        same_agency_fk("verifications", "job_id", "job_orders"),
        same_agency_fk("verifications", "created_by_user_id", "users"),
        same_agency_fk("verifications", "overridden_by_user_id", "users"),
        CheckConstraint(
            "(overridden_by_user_id IS NULL) = (override_reason IS NULL)"
            " AND (overridden_by_user_id IS NULL) = (overridden_at IS NULL)",
            name="override_complete",
        ),
        Index(
            "ix_verifications_agency_pair_created",
            "agency_id",
            "candidate_id",
            "job_id",
            "created_at",
        ),
    )

    candidate_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    # [{"name": "visa", "label": "...", "status": "passed|failed|unknown", "detail": "..."}]
    checks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    passed_all: Mapped[bool]
    created_by_user_id: Mapped[uuid.UUID | None]
    overridden_by_user_id: Mapped[uuid.UUID | None]
    override_reason: Mapped[str | None] = mapped_column(String(500))
    overridden_at: Mapped[datetime | None]
    # The failures the override accepted: ["rate: Asks $85/hr; the role pays up to $70/hr."].
    overridden_checks: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )

    overridden_by: Mapped["User | None"] = relationship(
        primaryjoin="Verification.overridden_by_user_id == User.id",
        foreign_keys="Verification.overridden_by_user_id",
        lazy="raise",
    )


class RtrConfirmation(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """The consultant agreed to be represented for this job (consent and right to represent).
    One per candidate and job; confirming again replaces the details."""

    __tablename__ = "rtr_confirmations"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_rtr_confirmations_agency_id_id"),
        UniqueConstraint("candidate_id", "job_id", name="uq_rtr_confirmations_pair"),
        same_agency_fk("rtr_confirmations", "candidate_id", "candidates"),
        same_agency_fk("rtr_confirmations", "job_id", "job_orders"),
        same_agency_fk("rtr_confirmations", "confirmed_by_user_id", "users"),
    )

    candidate_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    method: Mapped[RtrMethod] = mapped_column(_enum(RtrMethod, "rtr_method", 20))
    note: Mapped[str | None] = mapped_column(String(500))
    confirmed_by_user_id: Mapped[uuid.UUID]
    confirmed_at: Mapped[datetime]

    confirmed_by: Mapped["User"] = relationship(
        primaryjoin="RtrConfirmation.confirmed_by_user_id == User.id",
        foreign_keys="RtrConfirmation.confirmed_by_user_id",
        lazy="raise",
    )
