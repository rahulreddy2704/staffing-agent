"""Interview scheduling (C8): calendar connections, the times a client offers, and interviews.

- An *offer* is one submission's set of client-proposed slots and the public /i/<token> link the
  candidate picks from. A slot is first come, first served: a partial unique index allows one
  taken slot per job and start time, even across offers (the same client times offered to
  several candidates).
- An *interview* is a booked time. Its `sequence` is the iCalendar SEQUENCE: every change that
  has to reach a calendar (reschedule, cancel) raises it, and `calendar_synced_sequence` says
  what the calendar last got.
- A *notice* is one message about an interview to one party (candidate, recruiter, client). Its
  unique key makes every send idempotent, so a reminder can't go out twice.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Enum,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk
from app.modules.outreach.models import NEW_TOKEN, Channel


class CalendarProviderName(StrEnum):
    GOOGLE = "google"
    MICROSOFT = "microsoft"


class ConnectionStatus(StrEnum):
    CONNECTED = "connected"
    # The provider refused the saved token (revoked, expired): the recruiter reconnects.
    ERROR = "error"


class InterviewType(StrEnum):
    PHONE = "phone"
    VIDEO = "video"
    ONSITE = "onsite"


class OfferStatus(StrEnum):
    OPEN = "open"
    BOOKED = "booked"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class SlotStatus(StrEnum):
    OPEN = "open"
    TAKEN = "taken"
    # The client took the time back (the recruiter cancelled without re-offering it).
    WITHDRAWN = "withdrawn"


class InterviewStatus(StrEnum):
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW_CANDIDATE = "no_show_candidate"
    NO_SHOW_CLIENT = "no_show_client"


OUTCOME_STATUSES = (
    InterviewStatus.COMPLETED,
    InterviewStatus.NO_SHOW_CANDIDATE,
    InterviewStatus.NO_SHOW_CLIENT,
)


class Party(StrEnum):
    CANDIDATE = "candidate"
    RECRUITER = "recruiter"
    CLIENT = "client"


class NoticeKind(StrEnum):
    INVITE = "invite"
    UPDATE = "update"
    CANCEL = "cancel"
    REMINDER_24H = "reminder_24h"
    REMINDER_1H = "reminder_1h"
    # A heads-up email to the recruiter when the candidate booked, moved or cancelled.
    ALERT_BOOKED = "alert_booked"
    ALERT_RESCHEDULED = "alert_rescheduled"
    ALERT_CANCELLED = "alert_cancelled"


class NoticeStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    # Nothing to send (no address) or not worth sending (a reminder whose time passed).
    SKIPPED = "skipped"
    # Outreach refused the candidate's message (opt-out, no consent, quiet hours).
    BLOCKED = "blocked"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class CalendarConnection(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A recruiter's Google or Microsoft calendar. One per user. The refresh token is encrypted
    (app/core/secrets.py) and never returned."""

    __tablename__ = "calendar_connections"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_calendar_connections_agency_id_id"),
        UniqueConstraint("agency_id", "user_id", name="uq_calendar_connections_user"),
        same_agency_fk("calendar_connections", "user_id", "users"),
    )

    user_id: Mapped[uuid.UUID]
    provider: Mapped[CalendarProviderName] = mapped_column(
        _enum(CalendarProviderName, "calendar_provider", 10)
    )
    account_email: Mapped[str | None] = mapped_column(String(320))
    calendar_id: Mapped[str] = mapped_column(String(200), default="primary")
    refresh_token_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    access_token_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    access_expires_at: Mapped[datetime | None]
    status: Mapped[ConnectionStatus] = mapped_column(
        _enum(ConnectionStatus, "calendar_connection_status", 10),
        default=ConnectionStatus.CONNECTED,
        server_default=ConnectionStatus.CONNECTED.value,
    )
    last_error: Mapped[str | None] = mapped_column(String(500))
    last_used_at: Mapped[datetime | None]


class InterviewOffer(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "interview_offers"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_interview_offers_agency_id_id"),
        UniqueConstraint("token", name="uq_interview_offers_token"),
        same_agency_fk("interview_offers", "submission_id", "submissions"),
        same_agency_fk("interview_offers", "job_id", "job_orders"),
        same_agency_fk("interview_offers", "candidate_id", "candidates"),
        same_agency_fk("interview_offers", "created_by_user_id", "users"),
        same_agency_fk("interview_offers", "thread_id", "outreach_threads"),
        same_agency_fk("interview_offers", "link_message_id", "outreach_messages"),
        CheckConstraint("duration_minutes BETWEEN 15 AND 480", name="duration_range"),
        Index("ix_interview_offers_agency_submission", "agency_id", "submission_id"),
        Index("ix_interview_offers_agency_status", "agency_id", "status", "expires_at"),
        # One open offer per submission: a new one replaces it.
        Index(
            "uq_interview_offers_open",
            "agency_id",
            "submission_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )

    submission_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    created_by_user_id: Mapped[uuid.UUID | None]
    # 128 random bits, the only key to the public page (lookup_interview_link).
    token: Mapped[str] = mapped_column(String(32), server_default=text(NEW_TOKEN))
    status: Mapped[OfferStatus] = mapped_column(
        _enum(OfferStatus, "interview_offer_status", 10), default=OfferStatus.OPEN
    )
    expires_at: Mapped[datetime]
    # What every slot shares.
    interview_type: Mapped[InterviewType] = mapped_column(
        _enum(InterviewType, "interview_offer_type", 10)
    )
    duration_minutes: Mapped[int]
    # The client's time zone (IANA), for showing times when the browser's isn't known.
    timezone: Mapped[str] = mapped_column(String(64))
    meeting_link: Mapped[str | None] = mapped_column(String(2000))
    location: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    client_contact_name: Mapped[str | None] = mapped_column(String(200))
    client_contact_email: Mapped[str | None] = mapped_column(String(320))
    # The link: which conversation it went out in, and why it wasn't sent.
    thread_id: Mapped[uuid.UUID | None]
    link_message_id: Mapped[uuid.UUID | None]
    link_channel: Mapped[Channel | None] = mapped_column(
        _enum(Channel, "interview_link_channel", 10)
    )
    link_block_reason: Mapped[str | None] = mapped_column(String(30))
    other_times_requested_at: Mapped[datetime | None]
    other_times_note: Mapped[str | None] = mapped_column(String(500))


class InterviewSlot(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "interview_slots"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_interview_slots_agency_id_id"),
        UniqueConstraint("offer_id", "starts_at", name="uq_interview_slots_offer_start"),
        same_agency_fk("interview_slots", "offer_id", "interview_offers"),
        same_agency_fk("interview_slots", "job_id", "job_orders"),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        Index("ix_interview_slots_agency_offer", "agency_id", "offer_id", "starts_at"),
        # The lock: one taken slot per job and start time, across every offer.
        Index(
            "uq_interview_slots_taken",
            "agency_id",
            "job_id",
            "starts_at",
            unique=True,
            postgresql_where=text("status = 'taken'"),
        ),
    )

    offer_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    status: Mapped[SlotStatus] = mapped_column(
        _enum(SlotStatus, "interview_slot_status", 12), default=SlotStatus.OPEN
    )

    offer: Mapped[InterviewOffer] = relationship(
        primaryjoin="InterviewSlot.offer_id == InterviewOffer.id",
        foreign_keys="InterviewSlot.offer_id",
        lazy="raise",
    )


class Interview(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "interviews"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_interviews_agency_id_id"),
        UniqueConstraint("uid", name="uq_interviews_uid"),
        same_agency_fk("interviews", "submission_id", "submissions"),
        same_agency_fk("interviews", "job_id", "job_orders"),
        same_agency_fk("interviews", "candidate_id", "candidates"),
        same_agency_fk("interviews", "offer_id", "interview_offers"),
        same_agency_fk("interviews", "slot_id", "interview_slots"),
        same_agency_fk("interviews", "recruiter_user_id", "users"),
        same_agency_fk("interviews", "outcome_by_user_id", "users"),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        CheckConstraint("sequence >= 0", name="sequence_not_negative"),
        CheckConstraint("(status = 'cancelled') = (cancelled_at IS NOT NULL)", name="cancel_time"),
        CheckConstraint(
            "(status IN ('completed', 'no_show_candidate', 'no_show_client'))"
            " = (outcome_at IS NOT NULL)",
            name="outcome_time",
        ),
        Index("ix_interviews_agency_status_start", "agency_id", "status", "starts_at"),
        Index("ix_interviews_agency_recruiter", "agency_id", "recruiter_user_id", "starts_at"),
        Index("ix_interviews_agency_candidate", "agency_id", "candidate_id"),
        Index("ix_interviews_agency_job", "agency_id", "job_id"),
        # One upcoming interview per submission: a second booking must move this one.
        Index(
            "uq_interviews_scheduled",
            "agency_id",
            "submission_id",
            unique=True,
            postgresql_where=text("status = 'scheduled'"),
        ),
        # The dispatcher's scans (lookup_interview_due).
        Index(
            "ix_interviews_scheduled_start",
            "starts_at",
            postgresql_where=text("status = 'scheduled'"),
        ),
        Index(
            "ix_interviews_unsynced",
            "updated_at",
            postgresql_where=text(
                "calendar_synced_sequence IS NULL OR calendar_synced_sequence < sequence"
            ),
        ),
    )

    submission_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    offer_id: Mapped[uuid.UUID | None]
    slot_id: Mapped[uuid.UUID | None]
    recruiter_user_id: Mapped[uuid.UUID]
    status: Mapped[InterviewStatus] = mapped_column(
        _enum(InterviewStatus, "interview_status", 20), default=InterviewStatus.SCHEDULED
    )
    interview_type: Mapped[InterviewType] = mapped_column(
        _enum(InterviewType, "interview_type", 10)
    )
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    timezone: Mapped[str] = mapped_column(String(64))
    meeting_link: Mapped[str | None] = mapped_column(String(2000))
    location: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    client_contact_name: Mapped[str | None] = mapped_column(String(200))
    client_contact_email: Mapped[str | None] = mapped_column(String(320))
    # The iCalendar UID, stable for the interview's life, and its SEQUENCE.
    uid: Mapped[str] = mapped_column(String(120))
    sequence: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    # When the current time was confirmed to everyone (the reminders count from the start
    # time, but one for a time that was agreed minutes ago would be noise).
    confirmed_at: Mapped[datetime]
    booked_by: Mapped[Party] = mapped_column(_enum(Party, "interview_booked_by", 10))
    calendar_provider: Mapped[str | None] = mapped_column(String(20))
    calendar_event_id: Mapped[str | None] = mapped_column(String(300))
    calendar_synced_sequence: Mapped[int | None]
    calendar_error: Mapped[str | None] = mapped_column(String(500))
    cancelled_at: Mapped[datetime | None]
    cancelled_by: Mapped[Party | None] = mapped_column(_enum(Party, "interview_cancelled_by", 10))
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    outcome_at: Mapped[datetime | None]
    outcome_by_user_id: Mapped[uuid.UUID | None]

    offer: Mapped[InterviewOffer | None] = relationship(
        primaryjoin="Interview.offer_id == InterviewOffer.id",
        foreign_keys="Interview.offer_id",
        lazy="raise",
    )
    slot: Mapped[InterviewSlot | None] = relationship(
        primaryjoin="Interview.slot_id == InterviewSlot.id",
        foreign_keys="Interview.slot_id",
        lazy="raise",
    )


class InterviewNotice(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "interview_notices"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_interview_notices_agency_id_id"),
        # Idempotency: one notice of a kind to a party per version of the interview.
        UniqueConstraint(
            "interview_id", "kind", "audience", "sequence", name="uq_interview_notices_once"
        ),
        same_agency_fk("interview_notices", "interview_id", "interviews"),
        same_agency_fk("interview_notices", "outreach_message_id", "outreach_messages"),
        Index("ix_interview_notices_agency_interview", "agency_id", "interview_id"),
        Index(
            "ix_interview_notices_queued", "updated_at", postgresql_where=text("status = 'queued'")
        ),
    )

    interview_id: Mapped[uuid.UUID]
    kind: Mapped[NoticeKind] = mapped_column(_enum(NoticeKind, "interview_notice_kind", 20))
    audience: Mapped[Party] = mapped_column(_enum(Party, "interview_notice_audience", 10))
    channel: Mapped[Channel] = mapped_column(_enum(Channel, "interview_notice_channel", 10))
    address: Mapped[str | None] = mapped_column(String(320))
    sequence: Mapped[int]
    status: Mapped[NoticeStatus] = mapped_column(
        _enum(NoticeStatus, "interview_notice_status", 10), default=NoticeStatus.QUEUED
    )
    detail: Mapped[str | None] = mapped_column(String(500))
    outreach_message_id: Mapped[uuid.UUID | None]
    sent_at: Mapped[datetime | None]

    interview: Mapped[Interview] = relationship(
        primaryjoin="InterviewNotice.interview_id == Interview.id",
        foreign_keys="InterviewNotice.interview_id",
        lazy="raise",
    )
