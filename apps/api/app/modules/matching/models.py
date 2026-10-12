import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, Enum, Float, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.ai.embeddings import EMBEDDING_DIMENSIONS
from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.candidates.models import Candidate
    from app.modules.jobs.models import JobOrder


class RunStatus(StrEnum):
    QUEUED = "queued"
    COMPLETED = "completed"
    FAILED = "failed"


class RunTrigger(StrEnum):
    ACTIVATION = "activation"
    # An on-hold job made active again.
    REACTIVATION = "reactivation"
    MANUAL = "manual"
    # A past candidate said they're open to roles again (reactivation, C10).
    CANDIDATE_OPEN = "candidate_open"


class Ranker(StrEnum):
    AI = "ai"
    RULES = "rules"


class MatchStatus(StrEnum):
    NEW = "new"
    SHORTLISTED = "shortlisted"
    REJECTED = "rejected"
    CONTACTED = "contacted"
    # The consultant's submission for this requirement went out (BS5 sets it; not editable).
    APPLIED = "applied"


class RejectionReason(StrEnum):
    MISSING_SKILLS = "missing_skills"
    NOT_ENOUGH_EXPERIENCE = "not_enough_experience"
    RATE_TOO_HIGH = "rate_too_high"
    LOCATION = "location"
    WORK_AUTHORIZATION = "work_authorization"
    NOT_AVAILABLE = "not_available"
    NOT_INTERESTED = "not_interested"
    OTHER = "other"


class MatchResponse(StrEnum):
    """How the candidate answered outreach about this job (C4)."""

    INTERESTED = "interested"
    NOT_INTERESTED = "not_interested"
    QUESTION = "question"
    WRONG_NUMBER = "wrong_number"
    OPT_OUT = "opt_out"


class ContactChannel(StrEnum):
    PHONE = "phone"
    EMAIL = "email"
    SMS = "sms"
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


class JobEmbedding(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """The job's vector for candidate search (its title, requirements and description)."""

    __tablename__ = "job_embeddings"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_job_embeddings_job_id"),
        same_agency_fk("job_embeddings", "job_id", "job_orders"),
    )

    job_id: Mapped[uuid.UUID]
    model: Mapped[str] = mapped_column(String(100))
    # SHA-256 of the embedded text and model: an unchanged job isn't embedded again.
    content_sha256: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIMENSIONS))

    job: Mapped["JobOrder"] = relationship(
        primaryjoin="JobEmbedding.job_id == JobOrder.id",
        foreign_keys="JobEmbedding.job_id",
        lazy="raise",
    )


class MatchRun(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One matching pass for a job: hard filters, retrieval, then ranking."""

    __tablename__ = "match_runs"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_match_runs_agency_id_id"),
        same_agency_fk("match_runs", "job_id", "job_orders"),
        same_agency_fk("match_runs", "requested_by_user_id", "users"),
        Index("ix_match_runs_agency_job_created", "agency_id", "job_id", "created_at"),
    )

    job_id: Mapped[uuid.UUID]
    status: Mapped[RunStatus] = mapped_column(
        _enum(RunStatus, "match_run_status", 20), default=RunStatus.QUEUED, server_default="queued"
    )
    trigger: Mapped[RunTrigger] = mapped_column(_enum(RunTrigger, "match_run_trigger", 20))
    # Null when the system started the run.
    requested_by_user_id: Mapped[uuid.UUID | None]
    # SHA-256 of the job fields matching used; a later edit makes the results out of date.
    inputs_sha256: Mapped[str | None] = mapped_column(String(64))
    ranker: Mapped[Ranker | None] = mapped_column(_enum(Ranker, "match_ranker", 10))
    used_embeddings: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    prompt_id: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    candidates_total: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    eligible_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    retrieved_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    ranked_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    # How many candidates each hard filter removed: {"status": 3, "location": 41, ...}.
    excluded: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    # Milliseconds per stage: {"filter": 40, "retrieve": 120, "rank": 5200, "total": 5400}.
    timings: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    # Shown to the user, e.g. "AI ranking is off, so candidates are ranked by rules."
    warning: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(String(500))
    completed_at: Mapped[datetime | None]

    job: Mapped["JobOrder"] = relationship(
        primaryjoin="MatchRun.job_id == JobOrder.id", foreign_keys="MatchRun.job_id", lazy="raise"
    )


class Match(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A candidate ranked for a job, and what the recruiter decided about them.

    A re-run updates the score and rank but never the recruiter's decision. Undecided matches
    that drop out of a new run's results are removed; decided ones stay with rank null.
    """

    __tablename__ = "matches"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_matches_agency_id_id"),
        UniqueConstraint("job_id", "candidate_id", name="uq_matches_job_candidate"),
        same_agency_fk("matches", "job_id", "job_orders"),
        same_agency_fk("matches", "candidate_id", "candidates"),
        same_agency_fk("matches", "run_id", "match_runs"),
        same_agency_fk("matches", "decided_by_user_id", "users"),
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
        CheckConstraint(
            "(status = 'rejected') = (rejection_reason IS NOT NULL)", name="rejection_has_reason"
        ),
        Index("ix_matches_agency_job_status", "agency_id", "job_id", "status"),
        Index("ix_matches_agency_candidate", "agency_id", "candidate_id"),
    )

    job_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    # The latest run that ranked this candidate.
    run_id: Mapped[uuid.UUID]
    score: Mapped[int]
    # 1 = best, in the latest run. Null when the latest run didn't rank the candidate.
    rank: Mapped[int | None]
    scored_by: Mapped[Ranker] = mapped_column(_enum(Ranker, "match_scored_by", 10))
    # The rules score, kept next to an AI score for comparison.
    rules_score: Mapped[int]
    # Cosine similarity of the job and candidate vectors; null without embeddings.
    similarity: Mapped[float | None] = mapped_column(Float)
    # {"summary": "...", "strengths": [...], "gaps": [...]}
    reasons: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    # [{"skill": "Java", "kind": "must", "found": true, "evidence": "skills"}]
    skill_coverage: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # Things to confirm: work_authorization_unknown, location_unknown, rate_above_max.
    flags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))
    status: Mapped[MatchStatus] = mapped_column(
        _enum(MatchStatus, "match_status", 20), default=MatchStatus.NEW, server_default="new"
    )
    rejection_reason: Mapped[RejectionReason | None] = mapped_column(
        _enum(RejectionReason, "match_rejection_reason", 30)
    )
    rejection_note: Mapped[str | None] = mapped_column(String(500))
    decided_by_user_id: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None]
    contacted_at: Mapped[datetime | None]
    contact_channel: Mapped[ContactChannel | None] = mapped_column(
        _enum(ContactChannel, "match_contact_channel", 10)
    )
    # The candidate's latest reply about this job, as classified (C4).
    response: Mapped[MatchResponse | None] = mapped_column(
        _enum(MatchResponse, "match_response", 20)
    )
    responded_at: Mapped[datetime | None]

    candidate: Mapped["Candidate"] = relationship(
        primaryjoin="Match.candidate_id == Candidate.id",
        foreign_keys="Match.candidate_id",
        lazy="raise",
    )
    run: Mapped[MatchRun] = relationship(
        primaryjoin="Match.run_id == MatchRun.id", foreign_keys="Match.run_id", lazy="raise"
    )
    decided_by: Mapped["User | None"] = relationship(
        primaryjoin="Match.decided_by_user_id == User.id",
        foreign_keys="Match.decided_by_user_id",
        lazy="raise",
    )
