import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Computed,
    Enum,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.ai.embeddings import EMBEDDING_DIMENSIONS
from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk

if TYPE_CHECKING:
    from app.modules.auth.models import User


class WorkAuthorization(StrEnum):
    US_CITIZEN = "us_citizen"
    GREEN_CARD = "green_card"
    GC_EAD = "gc_ead"
    H1B = "h1b"
    H4_EAD = "h4_ead"
    L2_EAD = "l2_ead"
    OPT_EAD = "opt_ead"
    STEM_OPT_EAD = "stem_opt_ead"
    CPT = "cpt"
    TN = "tn"
    OTHER = "other"


class CandidateStatus(StrEnum):
    ACTIVE = "active"
    PLACED = "placed"
    INACTIVE = "inactive"
    DO_NOT_USE = "do_not_use"


class BenchStatus(StrEnum):
    """Where a bench consultant is in being marketed (BS0)."""

    ON_BENCH = "on_bench"
    MARKETING = "marketing"
    SUBMITTED = "submitted"
    INTERVIEWING = "interviewing"
    PLACED = "placed"
    PAUSED = "paused"


class TaxTerm(StrEnum):
    """Employment terms a bench consultant accepts."""

    C2C = "c2c"
    W2 = "w2"
    TEN99 = "1099"


TAX_TERM_VALUES = ", ".join(f"'{term.value}'" for term in TaxTerm)


class CandidateSource(StrEnum):
    RESUME_UPLOAD = "resume_upload"
    CSV_IMPORT = "csv_import"


class ConsentSource(StrEnum):
    """Where a candidate's SMS consent came from (the evidence kept with sms_opt_in)."""

    CSV_IMPORT = "csv_import"  # the agency's records, with an attestation at import
    MANUAL = "manual"  # a recruiter ticked the box on the profile
    INBOUND_TEXT = "inbound_text"  # the candidate texted START
    API = "api"  # reserved for API clients


class RateUnit(StrEnum):
    HOUR = "hour"
    YEAR = "year"


class ResumeStatus(StrEnum):
    QUEUED = "queued"
    PARSED = "parsed"
    FAILED = "failed"
    # The identical file is already on the candidate; kept for the upload record, not parsed.
    DUPLICATE = "duplicate"


class MatchReason(StrEnum):
    """Why a resume or CSV row was merged into an existing candidate."""

    EMAIL = "email"
    PHONE = "phone"
    LINKEDIN = "linkedin"
    NAME = "name"
    # Uploaded from the candidate's own page, so no matching was needed.
    UPLOADED_TO_CANDIDATE = "uploaded_to_candidate"


class ImportKind(StrEnum):
    RESUMES = "resumes"
    CSV = "csv"


class ImportStatus(StrEnum):
    PENDING_MAPPING = "pending_mapping"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


# The generated columns call these IMMUTABLE helpers (created in migration 0002), because
# array_to_string() and array casts are only STABLE in Postgres.
_SEARCH_VECTOR = (
    "setweight(to_tsvector('simple', coalesce(full_name, '')), 'A')"
    " || setweight(to_tsvector('english', coalesce(title, '')), 'A')"
    " || setweight(to_tsvector('english', sp_array_text(skills)), 'B')"
    " || setweight(to_tsvector('simple', coalesce(city, '') || ' ' || coalesce(state, '')), 'C')"
    " || setweight(to_tsvector('english', coalesce(summary, '')), 'D')"
)


class Candidate(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "candidates"
    __table_args__ = (
        # Target of same-agency foreign keys (see same_agency_fk).
        UniqueConstraint("agency_id", "id", name="uq_candidates_agency_id_id"),
        CheckConstraint("rate_expectation IS NULL OR rate_expectation >= 0", name="rate_positive"),
        CheckConstraint("(rate_expectation IS NULL) = (rate_unit IS NULL)", name="rate_has_unit"),
        Index("ix_candidates_emails", "emails", postgresql_using="gin"),
        Index("ix_candidates_phones", "phones", postgresql_using="gin"),
        Index("ix_candidates_skill_keys", "skill_keys", postgresql_using="gin"),
        Index("ix_candidates_search_vector", "search_vector", postgresql_using="gin"),
        # Fuzzy dedup looks candidates up by surname: name_key = 'smith' or LIKE 'smith %'.
        Index(
            "ix_candidates_agency_name_key",
            "agency_id",
            "name_key",
            postgresql_ops={"name_key": "varchar_pattern_ops"},
        ),
        Index("ix_candidates_agency_linkedin", "agency_id", "linkedin_url"),
        Index("ix_candidates_agency_updated", "agency_id", "updated_at"),
        Index("ix_candidates_agency_contacted", "agency_id", "last_contacted_at"),
        # Bench Sales (BS0).
        same_agency_fk("candidates", "marketing_owner_user_id", "users"),
        CheckConstraint("is_bench = (bench_status IS NOT NULL)", name="bench_has_status"),
        CheckConstraint("is_bench = (bench_since IS NOT NULL)", name="bench_has_since"),
        CheckConstraint(
            "coalesce(target_rate_min, 0) >= 0 AND coalesce(target_rate_max, 0) >= 0",
            name="target_rate_not_negative",
        ),
        CheckConstraint(
            "target_rate_min IS NULL OR target_rate_max IS NULL"
            " OR target_rate_min <= target_rate_max",
            name="target_rate_ordered",
        ),
        CheckConstraint(
            "(target_rate_unit IS NULL) = (target_rate_min IS NULL AND target_rate_max IS NULL)",
            name="target_rate_has_unit",
        ),
        CheckConstraint(
            f"tax_terms_ok <@ ARRAY[{TAX_TERM_VALUES}]::text[]", name="tax_terms_values"
        ),
        Index("ix_candidates_agency_bench", "agency_id", "is_bench", "bench_status"),
        same_agency_fk("candidates", "sms_consent_by_user_id", "users"),
        Index("ix_candidates_agency_marketing_owner", "agency_id", "marketing_owner_user_id"),
    )

    full_name: Mapped[str] = mapped_column(String(200))
    # Normalized, surname first ("smith john"), for duplicate detection only.
    name_key: Mapped[str] = mapped_column(String(200))
    # Normalized (lowercase emails, E.164 phones); the first one is the primary.
    emails: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    phones: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    linkedin_url: Mapped[str | None] = mapped_column(String(300))
    title: Mapped[str | None] = mapped_column(String(200))
    # The resume's own summary section, never a generated one.
    summary: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(100))
    work_authorization: Mapped[WorkAuthorization | None] = mapped_column(
        _enum(WorkAuthorization, "work_authorization", 20)
    )
    skills: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    skill_keys: Mapped[list[str]] = mapped_column(
        ARRAY(Text), Computed("sp_lower_array(skills)", persisted=True)
    )
    years_experience: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    rate_expectation: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    rate_unit: Mapped[RateUnit | None] = mapped_column(_enum(RateUnit, "rate_unit", 10))
    availability: Mapped[str | None] = mapped_column(String(200))
    source: Mapped[CandidateSource] = mapped_column(_enum(CandidateSource, "candidate_source", 20))
    # Where the candidate originally came from, as the agency's ATS recorded it ("Dice").
    source_detail: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[CandidateStatus] = mapped_column(
        _enum(CandidateStatus, "candidate_status", 20),
        default=CandidateStatus.ACTIVE,
        server_default=CandidateStatus.ACTIVE.value,
    )
    # No SMS consent is assumed (TCPA). It's given by an attested CSV import of a new
    # candidate, a recruiter's edit, or the candidate texting START; the last grant is kept
    # as evidence below (never cleared by an opt-out). Resume parsing never sets it.
    sms_opt_in: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    sms_consent_source: Mapped[ConsentSource | None] = mapped_column(
        _enum(ConsentSource, "sms_consent_source", 20)
    )
    sms_consent_at: Mapped[datetime | None]
    sms_consent_by_user_id: Mapped[uuid.UUID | None]
    email_opt_out: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    last_contacted_at: Mapped[datetime | None]
    # Fields a recruiter edited by hand. Later parses and imports never overwrite them.
    edited_fields: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR, Computed(_SEARCH_VECTOR, persisted=True), deferred=True
    )

    # --- Bench Sales (BS0): the agency's own consultants, marketed to C2C requirements ---
    is_bench: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # Set exactly when is_bench (CHECK); cleared when a consultant leaves the bench.
    bench_status: Mapped[BenchStatus | None] = mapped_column(_enum(BenchStatus, "bench_status", 20))
    bench_since: Mapped[date | None]
    visa_expiry: Mapped[date | None]
    target_rate_min: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    target_rate_max: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    target_rate_unit: Mapped[RateUnit | None] = mapped_column(
        _enum(RateUnit, "target_rate_unit", 10)
    )
    tax_terms_ok: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    # Null when unknown (the resume doesn't say and nobody entered it).
    relocation_ok: Mapped[bool | None]
    preferred_locations: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    remote_only: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # The recruiter marketing this consultant.
    marketing_owner_user_id: Mapped[uuid.UUID | None]

    marketing_owner: Mapped["User | None"] = relationship(
        primaryjoin="Candidate.marketing_owner_user_id == User.id",
        foreign_keys="Candidate.marketing_owner_user_id",
        lazy="raise",
    )

    @property
    def email(self) -> str | None:
        return self.emails[0] if self.emails else None

    def record_sms_consent(self, source: ConsentSource, user_id: uuid.UUID | None) -> None:
        self.sms_opt_in = True
        self.sms_consent_source = source
        self.sms_consent_at = datetime.now(UTC)
        self.sms_consent_by_user_id = user_id

    @property
    def days_on_bench(self) -> int | None:
        """Whole days since bench_since (UTC dates). None off the bench, and once placed."""
        if not self.is_bench or self.bench_since is None or self.bench_status == BenchStatus.PLACED:
            return None
        return max(0, (datetime.now(UTC).date() - self.bench_since).days)

    @property
    def phone(self) -> str | None:
        return self.phones[0] if self.phones else None


class CandidateImport(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One upload batch: several resumes, or one CSV file with its column mapping."""

    __tablename__ = "candidate_imports"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_candidate_imports_agency_id_id"),
        same_agency_fk("candidate_imports", "created_by_user_id", "users"),
        Index("ix_candidate_imports_agency_created", "agency_id", "created_at"),
    )

    kind: Mapped[ImportKind] = mapped_column(_enum(ImportKind, "import_kind", 10))
    # For resume batches the effective status is derived from the resumes (see imports.py).
    status: Mapped[ImportStatus] = mapped_column(_enum(ImportStatus, "import_status", 20))
    filename: Mapped[str | None] = mapped_column(String(255))
    file_key: Mapped[str | None] = mapped_column(String(300))
    # CSV only: {headers, sample_rows, suggested_mapping, delimiter, encoding}.
    preview: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    # CSV only: {csv header: candidate field}.
    column_mapping: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    total_rows: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    created_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    merged_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    skipped_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    failed_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    # [{"row": 12, "message": "..."}], capped (see imports.MAX_ROW_ERRORS).
    row_errors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    error_message: Mapped[str | None] = mapped_column(String(500))
    created_by_user_id: Mapped[uuid.UUID | None]
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]

    created_by: Mapped["User | None"] = relationship(
        primaryjoin="CandidateImport.created_by_user_id == User.id",
        foreign_keys="CandidateImport.created_by_user_id",
        lazy="raise",
    )


class CandidateResume(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "candidate_resumes"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_candidate_resumes_agency_id_id"),
        UniqueConstraint("candidate_id", "version", name="uq_candidate_resumes_version"),
        CheckConstraint("status <> 'parsed' OR version IS NOT NULL", name="parsed_has_version"),
        CheckConstraint(
            "version IS NULL OR candidate_id IS NOT NULL", name="version_has_candidate"
        ),
        same_agency_fk("candidate_resumes", "candidate_id", "candidates"),
        same_agency_fk("candidate_resumes", "import_id", "candidate_imports"),
        same_agency_fk("candidate_resumes", "uploaded_by_user_id", "users"),
        Index("ix_candidate_resumes_agency_candidate", "agency_id", "candidate_id"),
        Index("ix_candidate_resumes_agency_import", "agency_id", "import_id"),
        Index("ix_candidate_resumes_agency_sha256", "agency_id", "file_sha256"),
        Index("ix_candidate_resumes_agency_status", "agency_id", "status", "created_at"),
        Index("ix_candidate_resumes_search_vector", "search_vector", postgresql_using="gin"),
    )

    # Null until the parse finishes and duplicate detection picks the candidate, unless the
    # file was uploaded to a specific candidate (then it's set from the start).
    candidate_id: Mapped[uuid.UUID | None]
    import_id: Mapped[uuid.UUID | None]
    version: Mapped[int | None]
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    file_size: Mapped[int]
    file_key: Mapped[str] = mapped_column(String(300))
    file_sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[ResumeStatus] = mapped_column(
        _enum(ResumeStatus, "resume_status", 20),
        default=ResumeStatus.QUEUED,
        server_default=ResumeStatus.QUEUED.value,
    )
    # Null when the parse created a new candidate.
    match_reason: Mapped[MatchReason | None] = mapped_column(_enum(MatchReason, "match_reason", 30))
    error_message: Mapped[str | None] = mapped_column(String(500))
    attempts: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    raw_text: Mapped[str | None] = mapped_column(Text, deferred=True)
    parsed_json: Mapped[dict[str, Any] | None]
    prompt_id: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    parsed_at: Mapped[datetime | None]
    uploaded_by_user_id: Mapped[uuid.UUID | None]
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(raw_text, ''))", persisted=True),
        deferred=True,
    )

    # Relationships (not just foreign keys) make the unit of work insert parents first.
    candidate: Mapped[Candidate | None] = relationship(
        primaryjoin="CandidateResume.candidate_id == Candidate.id",
        foreign_keys="CandidateResume.candidate_id",
        lazy="raise",
    )
    candidate_import: Mapped[CandidateImport | None] = relationship(
        primaryjoin="CandidateResume.import_id == CandidateImport.id",
        foreign_keys="CandidateResume.import_id",
        lazy="raise",
    )


class CandidateEmbedding(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One vector per candidate, from their title, summary, skills and recent roles. Never
    their name or contact details (protected attributes stay out of matching)."""

    __tablename__ = "candidate_embeddings"
    __table_args__ = (
        UniqueConstraint("candidate_id", name="uq_candidate_embeddings_candidate_id"),
        same_agency_fk("candidate_embeddings", "candidate_id", "candidates"),
    )

    candidate_id: Mapped[uuid.UUID]
    model: Mapped[str] = mapped_column(String(100))
    # SHA-256 of the embedded text and model: unchanged input isn't embedded again.
    content_sha256: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIMENSIONS))

    candidate: Mapped[Candidate] = relationship(
        primaryjoin="CandidateEmbedding.candidate_id == Candidate.id",
        foreign_keys="CandidateEmbedding.candidate_id",
        lazy="raise",
    )
