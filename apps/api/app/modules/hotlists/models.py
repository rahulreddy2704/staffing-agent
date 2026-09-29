import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, Enum, Float, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk
from app.modules.matching.models import Ranker, RejectionReason, RunStatus

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.candidates.models import Candidate
    from app.modules.jobs.models import JobOrder


class HotlistTrigger(StrEnum):
    # The morning run for the whole bench.
    SCHEDULE = "schedule"
    # A job order or requirement was matched (new, reactivated or changed).
    NEW_JOB = "new_job"
    MANUAL = "manual"


class ItemStatus(StrEnum):
    NEW = "new"
    SHORTLISTED = "shortlisted"
    REJECTED = "rejected"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class HotlistRun(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One ranking of open job orders for one bench consultant.

    Runs requested together (the morning run, a refresh) share a batch_id and are ranked by
    one task, which loads the open job orders once for the whole batch.
    """

    __tablename__ = "hotlist_runs"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_hotlist_runs_agency_id_id"),
        same_agency_fk("hotlist_runs", "candidate_id", "candidates"),
        same_agency_fk("hotlist_runs", "requested_by_user_id", "users"),
        Index(
            "ix_hotlist_runs_agency_candidate_created", "agency_id", "candidate_id", "created_at"
        ),
        Index("ix_hotlist_runs_agency_batch", "agency_id", "batch_id"),
        Index(
            "ix_hotlist_runs_agency_queued",
            "agency_id",
            "created_at",
            postgresql_where=text("status = 'queued'"),
        ),
    )

    candidate_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID]
    status: Mapped[RunStatus] = mapped_column(
        _enum(RunStatus, "hotlist_run_status", 20),
        default=RunStatus.QUEUED,
        server_default="queued",
    )
    trigger: Mapped[HotlistTrigger] = mapped_column(_enum(HotlistTrigger, "hotlist_trigger", 20))
    # Null when the system started the run.
    requested_by_user_id: Mapped[uuid.UUID | None]
    # When the batch's task picked the run up. A batch requested after this starts a new one.
    started_at: Mapped[datetime | None]
    # SHA-256 of the consultant's profile and bench terms; a later edit makes it out of date.
    inputs_sha256: Mapped[str | None] = mapped_column(String(64))
    ranker: Mapped[Ranker | None] = mapped_column(_enum(Ranker, "hotlist_ranker", 10))
    used_embeddings: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    prompt_id: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    # Open job orders considered, how many passed the bench filters, and how many were listed.
    jobs_total: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    eligible_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    ranked_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    # How many jobs each filter removed: {"visa": 12, "tax_terms": 3, "decided": 2, ...}.
    excluded: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    # Milliseconds per stage for this consultant, plus the batch's total.
    timings: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    warning: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(String(500))
    completed_at: Mapped[datetime | None]

    candidate: Mapped["Candidate"] = relationship(
        primaryjoin="HotlistRun.candidate_id == Candidate.id",
        foreign_keys="HotlistRun.candidate_id",
        lazy="raise",
    )


class HotlistItem(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A job order on a consultant's hotlist, and what the recruiter decided about it.

    Like a match: a refresh updates the score and rank but never the decision. Undecided items
    that drop off the list are removed; decided ones stay with rank null, and a rejected job
    never comes back onto that consultant's list.
    """

    __tablename__ = "hotlist_items"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_hotlist_items_agency_id_id"),
        UniqueConstraint("candidate_id", "job_id", name="uq_hotlist_items_candidate_job"),
        same_agency_fk("hotlist_items", "candidate_id", "candidates"),
        same_agency_fk("hotlist_items", "job_id", "job_orders"),
        same_agency_fk("hotlist_items", "run_id", "hotlist_runs"),
        same_agency_fk("hotlist_items", "decided_by_user_id", "users"),
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
        CheckConstraint(
            "(status = 'rejected') = (rejection_reason IS NOT NULL)", name="rejection_has_reason"
        ),
        Index("ix_hotlist_items_agency_candidate_status", "agency_id", "candidate_id", "status"),
        Index("ix_hotlist_items_agency_job", "agency_id", "job_id"),
    )

    candidate_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    # The latest run that listed this job for the consultant.
    run_id: Mapped[uuid.UUID]
    score: Mapped[int]
    # 1 = best, in the latest run. Null when the latest run didn't list the job.
    rank: Mapped[int | None]
    scored_by: Mapped[Ranker] = mapped_column(_enum(Ranker, "hotlist_scored_by", 10))
    rules_score: Mapped[int]
    similarity: Mapped[float | None] = mapped_column(Float)
    # {"summary": "...", "strengths": [...], "gaps": [...]}
    reasons: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    skill_coverage: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # Things to confirm, from the bench filters (hotlists/fit.py).
    flags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))
    # SHA-256 of what the AI read (prompt, profile, job). An unchanged pair isn't sent again.
    assessed_sha256: Mapped[str | None] = mapped_column(String(64))
    # When the job first made the consultant's list ("new" on the hotlist).
    first_ranked_at: Mapped[datetime]
    status: Mapped[ItemStatus] = mapped_column(
        _enum(ItemStatus, "hotlist_item_status", 20), default=ItemStatus.NEW, server_default="new"
    )
    rejection_reason: Mapped[RejectionReason | None] = mapped_column(
        _enum(RejectionReason, "hotlist_rejection_reason", 30)
    )
    rejection_note: Mapped[str | None] = mapped_column(String(500))
    decided_by_user_id: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None]

    candidate: Mapped["Candidate"] = relationship(
        primaryjoin="HotlistItem.candidate_id == Candidate.id",
        foreign_keys="HotlistItem.candidate_id",
        lazy="raise",
    )
    job: Mapped["JobOrder"] = relationship(
        primaryjoin="HotlistItem.job_id == JobOrder.id",
        foreign_keys="HotlistItem.job_id",
        lazy="raise",
    )
    # Inserted in the same transaction as a new run's first items.
    run: Mapped[HotlistRun] = relationship(
        primaryjoin="HotlistItem.run_id == HotlistRun.id",
        foreign_keys="HotlistItem.run_id",
        lazy="raise",
    )
    decided_by: Mapped["User | None"] = relationship(
        primaryjoin="HotlistItem.decided_by_user_id == User.id",
        foreign_keys="HotlistItem.decided_by_user_id",
        lazy="raise",
    )
