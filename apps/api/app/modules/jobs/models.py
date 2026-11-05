import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    Computed,
    Enum,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk
from app.modules.candidates.models import TAX_TERM_VALUES, RateUnit, WorkAuthorization

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.clients.models import Client
    from app.modules.sources.models import Source
    from app.modules.vendors.models import Vendor


class JobStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    ON_HOLD = "on_hold"
    FILLED = "filled"
    CLOSED = "closed"


class JobPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class JobSource(StrEnum):
    MANUAL = "manual"
    PASTE = "paste"
    EMAIL = "email"
    # Vendor requirements a BS1 source fetched: a vendor inbox, or a job board.
    INBOX = "inbox"
    BOARD = "board"


class ParseStatus(StrEnum):
    QUEUED = "queued"
    PARSED = "parsed"
    FAILED = "failed"


class RemoteType(StrEnum):
    ONSITE = "onsite"
    HYBRID = "hybrid"
    REMOTE = "remote"


class EmploymentType(StrEnum):
    CONTRACT = "contract"
    CONTRACT_TO_HIRE = "contract_to_hire"
    DIRECT_HIRE = "direct_hire"


class JobKind(StrEnum):
    """A client's own job order (C2), or a requirement a vendor posted (BS2)."""

    CLIENT_JOB_ORDER = "client_job_order"
    EXTERNAL_REQUIREMENT = "external_requirement"


class ApplyMethod(StrEnum):
    """How a bench recruiter submits to an external requirement."""

    EMAIL = "email"
    PORTAL = "portal"
    EASY_APPLY = "easy_apply"
    UNKNOWN = "unknown"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


WORK_AUTH_VALUES = ", ".join(f"'{auth.value}'" for auth in WorkAuthorization)

_SEARCH_VECTOR = (
    "setweight(to_tsvector('english', coalesce(title, '')), 'A')"
    " || setweight(to_tsvector('english', sp_array_text(must_have_skills)), 'B')"
    " || setweight(to_tsvector('english', sp_array_text(nice_to_have_skills)), 'C')"
    " || setweight(to_tsvector('simple', coalesce(city, '') || ' ' || coalesce(state, '')), 'C')"
    " || setweight(to_tsvector('english', coalesce(description_raw, '')), 'D')"
)


class JobOrder(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "job_orders"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_job_orders_agency_id_id"),
        same_agency_fk("job_orders", "client_id", "clients"),
        same_agency_fk("job_orders", "owner_user_id", "users"),
        CheckConstraint("openings >= 1", name="openings_positive"),
        CheckConstraint(
            "coalesce(bill_rate, 0) >= 0 AND coalesce(pay_rate_min, 0) >= 0"
            " AND coalesce(pay_rate_max, 0) >= 0",
            name="rates_not_negative",
        ),
        CheckConstraint(
            "pay_rate_min IS NULL OR pay_rate_max IS NULL OR pay_rate_min <= pay_rate_max",
            name="pay_range_ordered",
        ),
        CheckConstraint(
            "rate_unit IS NOT NULL"
            " OR (bill_rate IS NULL AND pay_rate_min IS NULL AND pay_rate_max IS NULL)",
            name="rates_have_unit",
        ),
        CheckConstraint(
            f"work_auth_allowed <@ ARRAY[{WORK_AUTH_VALUES}]::text[]", name="work_auth_values"
        ),
        Index("ix_job_orders_agency_status_received", "agency_id", "status", "received_at"),
        Index("ix_job_orders_agency_owner", "agency_id", "owner_user_id"),
        Index("ix_job_orders_agency_client", "agency_id", "client_id"),
        Index("ix_job_orders_search_vector", "search_vector", postgresql_using="gin"),
        # --- External requirements (BS2) ---
        same_agency_fk("job_orders", "vendor_id", "vendors"),
        same_agency_fk("job_orders", "source_id", "sources"),
        same_agency_fk("job_orders", "raw_posting_id", "raw_postings"),
        # A raw posting becomes at most one requirement, however often intake runs.
        UniqueConstraint("agency_id", "raw_posting_id", name="uq_job_orders_raw_posting"),
        CheckConstraint(
            f"work_auth_blocked <@ ARRAY[{WORK_AUTH_VALUES}]::text[]",
            name="work_auth_blocked_values",
        ),
        CheckConstraint(f"tax_terms <@ ARRAY[{TAX_TERM_VALUES}]::text[]", name="tax_terms_values"),
        CheckConstraint("c2c_confidence BETWEEN 0 AND 1", name="c2c_confidence_range"),
        CheckConstraint(
            "(kind = 'external_requirement') = (apply_method IS NOT NULL)",
            name="requirement_has_apply_method",
        ),
        Index("ix_job_orders_agency_kind_received", "agency_id", "kind", "received_at"),
        Index("ix_job_orders_agency_dedupe_group", "agency_id", "dedupe_group_id"),
        Index("ix_job_orders_agency_vendor", "agency_id", "vendor_id"),
        Index("ix_job_orders_agency_source", "agency_id", "source_id"),
        Index("ix_job_orders_agency_gate_fingerprint", "agency_id", "gate_fingerprint"),
    )

    client_id: Mapped[uuid.UUID | None]
    owner_user_id: Mapped[uuid.UUID | None]
    kind: Mapped[JobKind] = mapped_column(
        _enum(JobKind, "job_kind", 30),
        default=JobKind.CLIENT_JOB_ORDER,
        server_default=JobKind.CLIENT_JOB_ORDER.value,
    )
    # Null while a parse is still running; activation requires it.
    title: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[JobStatus] = mapped_column(
        _enum(JobStatus, "job_status", 20), default=JobStatus.DRAFT, server_default="draft"
    )
    priority: Mapped[JobPriority] = mapped_column(
        _enum(JobPriority, "job_priority", 10), default=JobPriority.NORMAL, server_default="normal"
    )
    source: Mapped[JobSource] = mapped_column(_enum(JobSource, "job_source", 10))
    # When the job order reached the agency: the time-to-submit clock starts here.
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())
    activated_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]

    # What was pasted or emailed (plus the text of any attached JD).
    description_raw: Mapped[str | None] = mapped_column(Text)
    # Null for jobs typed in by hand (nothing to parse).
    parse_status: Mapped[ParseStatus | None] = mapped_column(
        _enum(ParseStatus, "job_parse_status", 10)
    )
    parse_error: Mapped[str | None] = mapped_column(String(500))
    parsed_json: Mapped[dict[str, Any] | None]
    prompt_id: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    parsed_at: Mapped[datetime | None]

    must_have_skills: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    nice_to_have_skills: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    min_years_experience: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(100))
    remote_type: Mapped[RemoteType | None] = mapped_column(_enum(RemoteType, "remote_type", 10))
    employment_type: Mapped[EmploymentType | None] = mapped_column(
        _enum(EmploymentType, "employment_type", 20)
    )
    duration_text: Mapped[str | None] = mapped_column(String(100))
    start_date: Mapped[date | None]
    openings: Mapped[int] = mapped_column(default=1, server_default=text("1"))
    # Bill rate: what the client pays the agency. Pay rate: what the candidate earns.
    bill_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    pay_rate_min: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    pay_rate_max: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    rate_unit: Mapped[RateUnit | None] = mapped_column(_enum(RateUnit, "job_rate_unit", 10))
    # WorkAuthorization values; empty means the job doesn't restrict work authorization.
    work_auth_allowed: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    # Corp-to-corp: null when the job order doesn't say.
    c2c_allowed: Mapped[bool | None]

    # --- External requirements (BS2). The classifier fills the terms from the posting; see
    # app/modules/requirements. On a requirement, work_auth_allowed and c2c_allowed are the
    # classifier's too (a recruiter's edit still wins).
    # Work authorizations the posting refuses ("No H1B").
    work_auth_blocked: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    # TaxTerm values the posting accepts; empty means it doesn't say.
    tax_terms: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    # How sure the classifier is of c2c_allowed (null when c2c_allowed is null).
    c2c_confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    # False for "no third party / no layers"; null when the posting doesn't say.
    third_party_ok: Mapped[bool | None]
    # The classifier's version and the clauses each verdict came from.
    classification: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'")
    )
    external_id: Mapped[str | None] = mapped_column(String(500))
    posting_url: Mapped[str | None] = mapped_column(String(2000))
    posted_at: Mapped[datetime | None]
    # Past this, the requirement is stale and leaves the feed (requirements.service.is_open).
    expires_at: Mapped[datetime | None]
    vendor_id: Mapped[uuid.UUID | None]
    vendor_contact_email: Mapped[str | None] = mapped_column(String(320))
    vendor_contact_name: Mapped[str | None] = mapped_column(String(200))
    end_client: Mapped[str | None] = mapped_column(String(200))
    # Set on every requirement; null on client job orders.
    apply_method: Mapped[ApplyMethod | None] = mapped_column(
        _enum(ApplyMethod, "job_apply_method", 20)
    )
    # The same role posted by several vendors shares one id (a lone posting uses its own).
    dedupe_group_id: Mapped[uuid.UUID | None]
    # The BS1 source and raw posting a fetched requirement came from (null for pastes).
    source_id: Mapped[uuid.UUID | None]
    raw_posting_id: Mapped[uuid.UUID | None]
    # The BS8 gate's fingerprint of the posting (title, end client, city/state, skills); null for
    # requirements made before the gate existed and for pastes. Duplicates are matched on it.
    gate_fingerprint: Mapped[str | None] = mapped_column(String(64))
    interview_process: Mapped[str | None] = mapped_column(Text)
    # Fields a recruiter edited. A re-parse never overwrites them.
    edited_fields: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR, Computed(_SEARCH_VECTOR, persisted=True), deferred=True
    )

    client: Mapped["Client | None"] = relationship(
        primaryjoin="JobOrder.client_id == Client.id",
        foreign_keys="JobOrder.client_id",
        lazy="raise",
    )
    owner: Mapped["User | None"] = relationship(
        primaryjoin="JobOrder.owner_user_id == User.id",
        foreign_keys="JobOrder.owner_user_id",
        lazy="raise",
    )
    # Created in the same transaction as the requirement, so the relationship orders INSERTs.
    vendor: Mapped["Vendor | None"] = relationship(
        primaryjoin="JobOrder.vendor_id == Vendor.id",
        foreign_keys="JobOrder.vendor_id",
        lazy="raise",
    )
    # `source` is C2's JobSource column; this is the BS1 sources row.
    origin: Mapped["Source | None"] = relationship(
        primaryjoin="JobOrder.source_id == Source.id",
        foreign_keys="JobOrder.source_id",
        lazy="raise",
    )


class JobIntakeEmail(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """The email a job order arrived in. The raw message is kept in file storage."""

    __tablename__ = "job_intake_emails"
    __table_args__ = (
        # SendGrid retries a webhook it thinks failed; the same message never makes two jobs.
        UniqueConstraint("agency_id", "message_id", name="uq_job_intake_emails_message_id"),
        UniqueConstraint("job_id", name="uq_job_intake_emails_job_id"),
        same_agency_fk("job_intake_emails", "job_id", "job_orders"),
    )

    job_id: Mapped[uuid.UUID]
    message_id: Mapped[str] = mapped_column(String(300))
    from_email: Mapped[str | None] = mapped_column(String(320))
    from_name: Mapped[str | None] = mapped_column(String(200))
    subject: Mapped[str | None] = mapped_column(String(500))
    spf: Mapped[str | None] = mapped_column(String(50))
    dkim: Mapped[str | None] = mapped_column(String(300))
    attachment_names: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    file_key: Mapped[str] = mapped_column(String(300))
    received_at: Mapped[datetime]

    job: Mapped[JobOrder] = relationship(
        primaryjoin="JobIntakeEmail.job_id == JobOrder.id",
        foreign_keys="JobIntakeEmail.job_id",
        lazy="raise",
    )
