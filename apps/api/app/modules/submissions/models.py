import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Enum,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk
from app.modules.candidates.models import RateUnit
from app.modules.jobs.models import ApplyMethod

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.candidates.models import Candidate
    from app.modules.jobs.models import JobOrder
    from app.modules.vendors.models import Vendor


class SubmissionStatus(StrEnum):
    # Prepared in the portal; nothing has left the agency yet.
    READY = "ready"
    # C6: a client submittal pack waiting for an owner, admin or the job's recruiter to approve.
    PENDING_APPROVAL = "pending_approval"
    APPLIED = "applied"
    VENDOR_ACK = "vendor_ack"
    INTERVIEW = "interview"
    REJECTED = "rejected"
    PLACED = "placed"
    WITHDRAWN = "withdrawn"


class AppliedVia(StrEnum):
    # The recruiter applied on the site and confirmed it in the portal ("Applied? Yes").
    PORTAL = "portal"
    # Sent from the recruiter's mailbox by StaffPilot.
    EMAIL = "email"
    # The recruiter submitted on the site and confirmed it in the Chrome extension.
    EXTENSION = "extension"


class EmailStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"


class ResumeKind(StrEnum):
    # BS4's approved tailored resume.
    TAILORED = "tailored"
    # The consultant's own latest resume, unchanged.
    BASE = "base"
    # C6's client-ready resume from the submittal pack (agency template, no contact details).
    SUBMITTAL = "submittal"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


# Nothing has left the agency yet.
UNSENT_STATUSES = frozenset({SubmissionStatus.READY, SubmissionStatus.PENDING_APPROVAL})
# Statuses that mean the consultant's profile went out to a vendor or site.
SENT_STATUSES = frozenset(
    {
        SubmissionStatus.APPLIED,
        SubmissionStatus.VENDOR_ACK,
        SubmissionStatus.INTERVIEW,
        SubmissionStatus.REJECTED,
        SubmissionStatus.PLACED,
    }
)
_SENT_VALUES = ", ".join(f"'{status.value}'" for status in sorted(SENT_STATUSES))


class Submission(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A bench consultant put forward for one requirement (BS5), tracked until placed (BS6).

    A consultant goes to an end client once, whichever vendor posted the role (rule 18):
    duplicates.find_duplicate() is checked under a lock on the candidate before anything is
    sent. Status changes go through service.set_status(), which logs each one.
    """

    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_submissions_agency_id_id"),
        same_agency_fk("submissions", "candidate_id", "candidates"),
        same_agency_fk("submissions", "job_id", "job_orders"),
        same_agency_fk("submissions", "vendor_id", "vendors"),
        same_agency_fk("submissions", "applied_by_user_id", "users"),
        same_agency_fk("submissions", "created_by_user_id", "users"),
        same_agency_fk("submissions", "rtr_confirmed_by_user_id", "users"),
        CheckConstraint("coalesce(rate_submitted, 0) >= 0", name="rate_not_negative"),
        CheckConstraint("(rate_submitted IS NULL) = (rate_unit IS NULL)", name="rate_has_unit"),
        CheckConstraint(
            f"status NOT IN ({_SENT_VALUES}) OR applied_at IS NOT NULL", name="sent_has_applied_at"
        ),
        CheckConstraint("(applied_at IS NULL) = (applied_via IS NULL)", name="applied_has_via"),
        CheckConstraint(
            "(applied_at IS NULL) = (applied_by_user_id IS NULL)", name="applied_has_user"
        ),
        CheckConstraint(
            "(rtr_confirmed_at IS NULL) = (rtr_confirmed_by_user_id IS NULL)", name="rtr_has_user"
        ),
        # One live submission per consultant and requirement. A withdrawn one frees the slot.
        Index(
            "uq_submissions_candidate_job_live",
            "agency_id",
            "candidate_id",
            "job_id",
            unique=True,
            postgresql_where=text("status <> 'withdrawn'"),
        ),
        Index("ix_submissions_agency_job", "agency_id", "job_id"),
        Index("ix_submissions_agency_vendor", "agency_id", "vendor_id"),
        Index(
            "ix_submissions_agency_candidate_end_client",
            "agency_id",
            "candidate_id",
            "end_client_key",
        ),
        Index("ix_submissions_agency_status_changed", "agency_id", "status", "status_changed_at"),
        Index("ix_submissions_agency_applied", "agency_id", "applied_at"),
    )

    candidate_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    # The requirement's vendor (BS2), copied when applying.
    vendor_id: Mapped[uuid.UUID | None]
    # BS4's approved tailored resume, when there is one. No foreign key yet: BS5's tests
    # stand in for BS4 with a made-up id (test_apply.py); add it with a real one.
    tailored_resume_id: Mapped[uuid.UUID | None]
    # As shown to the recruiter; end_client_key is its normalized form for duplicate checks.
    end_client: Mapped[str | None] = mapped_column(String(200))
    end_client_key: Mapped[str | None] = mapped_column(String(200))
    method: Mapped[ApplyMethod] = mapped_column(_enum(ApplyMethod, "submission_method", 20))
    posting_url: Mapped[str | None] = mapped_column(String(2000))
    vendor_contact_email: Mapped[str | None] = mapped_column(String(320))
    rate_submitted: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    rate_unit: Mapped[RateUnit | None] = mapped_column(_enum(RateUnit, "submission_rate_unit", 10))
    # The consultant agreed to be represented for this role (right to represent).
    rtr_confirmed_at: Mapped[datetime | None]
    rtr_confirmed_by_user_id: Mapped[uuid.UUID | None]
    status: Mapped[SubmissionStatus] = mapped_column(
        _enum(SubmissionStatus, "submission_status", 20),
        default=SubmissionStatus.READY,
        server_default=SubmissionStatus.READY.value,
    )
    status_changed_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # Set once, when the profile first went out; kept if the submission is later withdrawn.
    applied_at: Mapped[datetime | None]
    applied_by_user_id: Mapped[uuid.UUID | None]
    applied_via: Mapped[AppliedVia | None] = mapped_column(
        _enum(AppliedVia, "submission_applied_via", 20)
    )
    note: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[uuid.UUID | None]
    # When it first reached each stage (BS6): the funnel and vendor stats count these, so an
    # interview that ended in a rejection still counts as an interview.
    vendor_responded_at: Mapped[datetime | None]
    interviewed_at: Mapped[datetime | None]
    placed_at: Mapped[datetime | None]
    # The recruiter's latest nudge to the vendor; the 48-hour reminder counts from it.
    followed_up_at: Mapped[datetime | None]
    # C6: rule 18 for a client submittal looks back this many days (the agency's setting when
    # the pack was made); None looks at every submission, as BS5 does.
    duplicate_window_days: Mapped[int | None]
    # When it went out: seconds since the job was received (C6's time-to-submit clock).
    time_to_submit_seconds: Mapped[int | None]

    candidate: Mapped["Candidate"] = relationship(
        primaryjoin="Submission.candidate_id == Candidate.id",
        foreign_keys="Submission.candidate_id",
        lazy="raise",
    )
    job: Mapped["JobOrder"] = relationship(
        primaryjoin="Submission.job_id == JobOrder.id",
        foreign_keys="Submission.job_id",
        lazy="raise",
    )
    vendor: Mapped["Vendor | None"] = relationship(
        primaryjoin="Submission.vendor_id == Vendor.id",
        foreign_keys="Submission.vendor_id",
        lazy="raise",
    )
    applied_by: Mapped["User | None"] = relationship(
        primaryjoin="Submission.applied_by_user_id == User.id",
        foreign_keys="Submission.applied_by_user_id",
        lazy="raise",
    )

    @property
    def was_sent(self) -> bool:
        """The profile went out at some point (withdrawn afterwards or not)."""
        return self.applied_at is not None


class SubmissionEmail(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A vendor email for a submission, sent from the recruiter's own mailbox."""

    __tablename__ = "submission_emails"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_submission_emails_agency_id_id"),
        UniqueConstraint("message_id", name="uq_submission_emails_message_id"),
        same_agency_fk("submission_emails", "submission_id", "submissions"),
        same_agency_fk("submission_emails", "sender_user_id", "users"),
        CheckConstraint("(status = 'sent') = (sent_at IS NOT NULL)", name="sent_has_time"),
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        Index("ix_submission_emails_agency_submission", "agency_id", "submission_id"),
    )

    submission_id: Mapped[uuid.UUID]
    sender_user_id: Mapped[uuid.UUID]
    to_email: Mapped[str] = mapped_column(String(320))
    cc_email: Mapped[str | None] = mapped_column(String(320))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    resume_kind: Mapped[ResumeKind | None] = mapped_column(
        _enum(ResumeKind, "submission_resume_kind", 10)
    )
    attachment_name: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[EmailStatus] = mapped_column(
        _enum(EmailStatus, "submission_email_status", 10),
        default=EmailStatus.QUEUED,
        server_default=EmailStatus.QUEUED.value,
    )
    # Generated before sending, so a vendor's reply can be matched to this email later.
    message_id: Mapped[str] = mapped_column(String(300))
    attempts: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    error: Mapped[str | None] = mapped_column(String(1000))
    sent_at: Mapped[datetime | None]

    submission: Mapped[Submission] = relationship(
        primaryjoin="SubmissionEmail.submission_id == Submission.id",
        foreign_keys="SubmissionEmail.submission_id",
        lazy="raise",
    )
