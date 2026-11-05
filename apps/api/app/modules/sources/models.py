import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    Enum,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk

if TYPE_CHECKING:
    from app.modules.auth.models import User


class AdapterKind(StrEnum):
    """Where requirements come from. Each kind is one SourceAdapter (adapters/)."""

    EMAIL_INBOX = "email_inbox"
    DICE = "dice"
    INDEED = "indeed"
    LINKEDIN = "linkedin"
    # Public job listings the site allows us to read (the free path). Needs no secret.
    PUBLIC_SITE = "public_site"


class Provider(StrEnum):
    """How an adapter reaches its source: a mail protocol or a jobs-data provider."""

    IMAP = "imap"
    APIFY = "apify"
    THEIRSTACK = "theirstack"
    # Our own polite fetch with the Scrapling parser. No provider account.
    SCRAPLING = "scrapling"


class RunStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class RunTrigger(StrEnum):
    SCHEDULE = "schedule"
    MANUAL = "manual"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class Source(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One configured feed of requirements: a mailbox, or a job board through a provider."""

    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_sources_agency_id_id"),
        UniqueConstraint("agency_id", "name", name="uq_sources_agency_name"),
        same_agency_fk("sources", "created_by_user_id", "users"),
        CheckConstraint("schedule_minutes BETWEEN 15 AND 1440", name="schedule_range"),
        CheckConstraint("consecutive_failures >= 0", name="failures_not_negative"),
        # The scheduler's scan (lookup_due_sources) reads only enabled sources.
        Index("ix_sources_due", "next_run_at", postgresql_where=text("enabled")),
    )

    name: Mapped[str] = mapped_column(String(100))
    adapter: Mapped[AdapterKind] = mapped_column(_enum(AdapterKind, "source_adapter", 20))
    provider: Mapped[Provider] = mapped_column(_enum(Provider, "source_provider", 20))
    # Settings the adapter validates (mailbox host and folder, search keywords, limits).
    # Never holds credentials: those are in secret_encrypted.
    config: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'"))
    # The password or API key, encrypted (app/core/secrets.py). Never returned by the API.
    secret_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    schedule_minutes: Mapped[int] = mapped_column(default=120, server_default=text("120"))
    enabled: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    # Adapter state between runs, e.g. the last IMAP UID read.
    cursor: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'"))
    next_run_at: Mapped[datetime | None]
    last_run_at: Mapped[datetime | None]
    last_success_at: Mapped[datetime | None]
    last_status: Mapped[RunStatus | None] = mapped_column(_enum(RunStatus, "source_status", 20))
    last_error: Mapped[str | None] = mapped_column(String(1000))
    # Failed runs in a row; each one doubles the wait before the next run (capped).
    consecutive_failures: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    created_by_user_id: Mapped[uuid.UUID | None]

    created_by: Mapped["User | None"] = relationship(
        primaryjoin="Source.created_by_user_id == User.id",
        foreign_keys="Source.created_by_user_id",
        lazy="raise",
    )


class SourceRun(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One finished fetch of a source. Written once, when the run ends."""

    __tablename__ = "source_runs"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_source_runs_agency_id_id"),
        same_agency_fk("source_runs", "source_id", "sources"),
        same_agency_fk("source_runs", "requested_by_user_id", "users"),
        Index("ix_source_runs_agency_source_started", "agency_id", "source_id", "started_at"),
    )

    source_id: Mapped[uuid.UUID]
    trigger: Mapped[RunTrigger] = mapped_column(_enum(RunTrigger, "source_run_trigger", 20))
    status: Mapped[RunStatus] = mapped_column(_enum(RunStatus, "source_run_status", 20))
    requested_by_user_id: Mapped[uuid.UUID | None]
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime]
    # What the adapter was asked for: items newer than this (null on a first run).
    since: Mapped[datetime | None]
    fetched_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    created_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    duplicate_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    # Items read but not stored (auto-replies, bounces, empty messages).
    skipped_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    error: Mapped[str | None] = mapped_column(String(1000))
    # Adapter notes, e.g. emails split and the queries a board search ran.
    details: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'"))

    source: Mapped[Source] = relationship(
        primaryjoin="SourceRun.source_id == Source.id",
        foreign_keys="SourceRun.source_id",
        lazy="raise",
    )


class RawPosting(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A requirement as a source delivered it, before BS2 turns it into a job order.

    A vendor email listing several requirements becomes one row per requirement.
    """

    __tablename__ = "raw_postings"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_raw_postings_agency_id_id"),
        # Exact repeats (the same text from the same sender or company) are stored once.
        UniqueConstraint("agency_id", "content_hash", name="uq_raw_postings_content_hash"),
        # The same item from one source is stored once, even if its text changes.
        UniqueConstraint(
            "agency_id", "source_id", "external_id", name="uq_raw_postings_source_external_id"
        ),
        same_agency_fk("raw_postings", "source_id", "sources"),
        same_agency_fk("raw_postings", "run_id", "source_runs"),
        Index("ix_raw_postings_agency_fetched", "agency_id", "fetched_at"),
        Index("ix_raw_postings_agency_source_fetched", "agency_id", "source_id", "fetched_at"),
        Index("ix_raw_postings_agency_message", "agency_id", "source_message_id"),
    )

    source_id: Mapped[uuid.UUID]
    run_id: Mapped[uuid.UUID]
    # The board's job id, or "<Message-ID>#<n>" for the n-th requirement in an email.
    external_id: Mapped[str] = mapped_column(String(500))
    # The email's Message-ID (null for board postings).
    source_message_id: Mapped[str | None] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(String(2000))
    title: Mapped[str | None] = mapped_column(String(300))
    company: Mapped[str | None] = mapped_column(String(200))
    location_text: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    posted_at: Mapped[datetime | None]
    fetched_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # When a later run saw the same item again (BS2 expires postings that stop appearing).
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # Who sent a vendor email.
    sender_email: Mapped[str | None] = mapped_column(String(320))
    sender_name: Mapped[str | None] = mapped_column(String(200))
    # Provider fields kept for BS2 (employment type, pay text, skills, email subject).
    raw: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'"))
    # The original message in file storage (emails only).
    file_key: Mapped[str | None] = mapped_column(String(300))
    content_hash: Mapped[str] = mapped_column(String(64))
    # Set when turning it into a requirement failed. Ingest skips it, so one bad posting can't
    # hold back the batch behind it.
    ingest_failed_at: Mapped[datetime | None]
    # Set when the BS8 gate cleared this posting's text (rejected, or past the 72 h hold). The row
    # stays as a dedupe key, and ingest never makes a requirement from it.
    text_cleared_at: Mapped[datetime | None]

    source: Mapped[Source] = relationship(
        primaryjoin="RawPosting.source_id == Source.id",
        foreign_keys="RawPosting.source_id",
        lazy="raise",
    )
    # Inserted in the same transaction as its run, so the relationship orders the INSERTs.
    run: Mapped[SourceRun] = relationship(
        primaryjoin="RawPosting.run_id == SourceRun.id",
        foreign_keys="RawPosting.run_id",
        lazy="raise",
    )


class SourceDailyStats(UUIDPrimaryKey, TenantScoped, Base):
    """One row per agency, source and day: what the BS8 gate evaluated and let through, and why
    it blocked the rest. BS9a adds the spend columns and BS11 the funnel. Counts only, no text."""

    __tablename__ = "source_daily_stats"
    __table_args__ = (
        UniqueConstraint("agency_id", "source_id", "day", name="uq_source_daily_stats_day"),
        same_agency_fk("source_daily_stats", "source_id", "sources"),
        CheckConstraint(
            "evaluated >= 0 AND passed >= 0 AND est_cost_micros >= 0", name="counts_not_negative"
        ),
    )

    source_id: Mapped[uuid.UUID]
    day: Mapped[date] = mapped_column(Date)
    evaluated: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    passed: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    # Blocked (or, in observe mode, would-be-blocked) postings by reason code.
    rejected: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'"))
    est_cost_micros: Mapped[int] = mapped_column(BigInteger, default=0, server_default=text("0"))
    soft_warned_at: Mapped[datetime | None]
    hard_stopped_at: Mapped[datetime | None]
