"""Outreach (C4): message templates, conversations, messages and opt-outs.

A thread is one conversation with one phone number or email address, the way the candidate
sees it on their phone or in their inbox. Each message records the job it was about; a reply
is attributed to the job of the last message sent before it (email replies exactly, through a
per-message reply+<token>@ address).
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Enum,
    Float,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk

if TYPE_CHECKING:
    from app.modules.candidates.models import Candidate

NEW_TOKEN = "replace(gen_random_uuid()::text, '-', '')"


class Channel(StrEnum):
    SMS = "sms"
    EMAIL = "email"


class Direction(StrEnum):
    OUTBOUND = "outbound"
    INBOUND = "inbound"


class MessageKind(StrEnum):
    # A message we start; counts toward the per-candidate limits and waits out quiet hours.
    OUTREACH = "outreach"
    # A reply to a candidate who wrote in the last 24 hours; exempt from limits and quiet hours.
    REPLY = "reply"
    # A notice about a step the candidate already took (an interview they booked: confirmation,
    # reminder, change). Needs consent and waits out quiet hours like outreach, but doesn't count
    # toward the per-candidate limits.
    SERVICE = "service"
    INBOUND = "inbound"


class MessageStatus(StrEnum):
    SCHEDULED = "scheduled"  # held until quiet hours end (send_after)
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    BLOCKED = "blocked"  # not sent: consent, opt-out or limits (block_reason)
    RECEIVED = "received"


class BlockReason(StrEnum):
    OPTED_OUT = "opted_out"
    NO_CONSENT = "no_consent"
    NO_ADDRESS = "no_address"
    INVALID_ADDRESS = "invalid_address"
    DO_NOT_USE = "do_not_use"
    LIMIT_REACHED = "limit_reached"
    NO_SMS_NUMBER = "no_sms_number"
    NO_POSTAL_ADDRESS = "no_postal_address"
    ALREADY_CONTACTED = "already_contacted"


class ReplyLabel(StrEnum):
    INTERESTED = "interested"
    NOT_INTERESTED = "not_interested"
    QUESTION = "question"
    WRONG_NUMBER = "wrong_number"
    OPT_OUT = "opt_out"
    OPT_IN = "opt_in"
    OTHER = "other"


class LabelSource(StrEnum):
    KEYWORD = "keyword"
    AI = "ai"
    RULES = "rules"
    RECRUITER = "recruiter"


class SuppressionReason(StrEnum):
    STOP = "stop"  # STOP-style keyword
    OPT_OUT_REPLY = "opt_out_reply"  # a reply read as "stop contacting me"
    UNSUBSCRIBE = "unsubscribe"  # email unsubscribe link or List-Unsubscribe
    WRONG_NUMBER = "wrong_number"
    CARRIER = "carrier"  # the carrier or Twilio reports the number unsubscribed


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class MessageTemplate(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "message_templates"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_message_templates_agency_id_id"),
        CheckConstraint("channel = 'email' OR subject IS NULL", name="subject_email_only"),
        Index("ix_message_templates_agency_channel", "agency_id", "channel"),
    )

    name: Mapped[str] = mapped_column(String(100))
    channel: Mapped[Channel] = mapped_column(_enum(Channel, "template_channel", 10))
    subject: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    is_default: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    archived_at: Mapped[datetime | None]
    created_by_user_id: Mapped[uuid.UUID | None]


class OutreachBatch(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One "contact top N" request from the matches tab."""

    __tablename__ = "outreach_batches"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_outreach_batches_agency_id_id"),
        same_agency_fk("outreach_batches", "job_id", "job_orders"),
        same_agency_fk("outreach_batches", "requested_by_user_id", "users"),
        Index("ix_outreach_batches_agency_job", "agency_id", "job_id", "created_at"),
    )

    job_id: Mapped[uuid.UUID]
    requested_by_user_id: Mapped[uuid.UUID | None]
    channel_mode: Mapped[str] = mapped_column(String(10))
    personalize: Mapped[bool]
    requested_count: Mapped[int]
    queued_count: Mapped[int]
    # [{"candidate_id": ..., "reason": "no_consent"}]
    skipped: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )


class OutreachThread(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "outreach_threads"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_outreach_threads_agency_id_id"),
        UniqueConstraint("agency_id", "channel", "address", name="uq_outreach_threads_address"),
        UniqueConstraint("public_token", name="uq_outreach_threads_public_token"),
        same_agency_fk("outreach_threads", "candidate_id", "candidates"),
        same_agency_fk("outreach_threads", "owner_user_id", "users"),
        Index("ix_outreach_threads_agency_last", "agency_id", "last_message_at"),
        Index("ix_outreach_threads_agency_candidate", "agency_id", "candidate_id"),
    )

    channel: Mapped[Channel] = mapped_column(_enum(Channel, "thread_channel", 10))
    # E.164 phone number or lowercase email address.
    address: Mapped[str] = mapped_column(String(320))
    # Null for a number that texted in and matches no candidate.
    candidate_id: Mapped[uuid.UUID | None]
    # The recruiter who last wrote to this address.
    owner_user_id: Mapped[uuid.UUID | None]
    # For unsubscribe links (lookup_outreach_link).
    public_token: Mapped[str] = mapped_column(String(32), server_default=text(NEW_TOKEN))
    last_message_at: Mapped[datetime | None]
    last_inbound_at: Mapped[datetime | None]
    unread_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    needs_reply: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    last_label: Mapped[ReplyLabel | None] = mapped_column(_enum(ReplyLabel, "thread_label", 20))

    candidate: Mapped["Candidate | None"] = relationship(
        primaryjoin="OutreachThread.candidate_id == Candidate.id",
        foreign_keys="OutreachThread.candidate_id",
        lazy="raise",
    )


class OutreachMessage(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "outreach_messages"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_outreach_messages_agency_id_id"),
        UniqueConstraint("reply_token", name="uq_outreach_messages_reply_token"),
        same_agency_fk("outreach_messages", "thread_id", "outreach_threads"),
        same_agency_fk("outreach_messages", "candidate_id", "candidates"),
        same_agency_fk("outreach_messages", "job_id", "job_orders"),
        same_agency_fk("outreach_messages", "batch_id", "outreach_batches"),
        same_agency_fk("outreach_messages", "template_id", "message_templates"),
        same_agency_fk("outreach_messages", "sent_by_user_id", "users"),
        CheckConstraint(
            "(status = 'blocked') = (block_reason IS NOT NULL)", name="blocked_has_reason"
        ),
        CheckConstraint(
            "status <> 'scheduled' OR send_after IS NOT NULL", name="scheduled_has_time"
        ),
        CheckConstraint(
            "label_confidence IS NULL OR label_confidence BETWEEN 0 AND 1", name="confidence_range"
        ),
        Index("ix_outreach_messages_agency_thread", "agency_id", "thread_id", "created_at"),
        Index("ix_outreach_messages_agency_job", "agency_id", "job_id", "candidate_id"),
        Index("ix_outreach_messages_agency_candidate", "agency_id", "candidate_id", "created_at"),
        Index("ix_outreach_messages_provider_id", "agency_id", "provider_message_id"),
        # Providers retry webhooks; a reply is stored once even when two retries race.
        Index(
            "uq_outreach_messages_inbound_provider_id",
            "agency_id",
            "provider_message_id",
            unique=True,
            postgresql_where=text("direction = 'inbound' AND provider_message_id IS NOT NULL"),
        ),
        # The dispatcher's scan (lookup_outreach_due).
        Index(
            "ix_outreach_messages_pending",
            "status",
            "send_after",
            postgresql_where=text("status IN ('scheduled', 'queued', 'sending')"),
        ),
        # Replies still waiting for a label (the dispatcher re-queues a lost classify task).
        Index(
            "ix_outreach_messages_unlabelled",
            "updated_at",
            postgresql_where=text("status = 'received' AND label IS NULL"),
        ),
    )

    thread_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID | None]
    job_id: Mapped[uuid.UUID | None]
    batch_id: Mapped[uuid.UUID | None]
    template_id: Mapped[uuid.UUID | None]
    channel: Mapped[Channel] = mapped_column(_enum(Channel, "message_channel", 10))
    direction: Mapped[Direction] = mapped_column(_enum(Direction, "message_direction", 10))
    kind: Mapped[MessageKind] = mapped_column(_enum(MessageKind, "message_kind", 10))
    status: Mapped[MessageStatus] = mapped_column(_enum(MessageStatus, "message_status", 20))
    block_reason: Mapped[BlockReason | None] = mapped_column(
        _enum(BlockReason, "message_block_reason", 30)
    )
    subject: Mapped[str | None] = mapped_column(String(200))
    # Outbound bodies may hold {{personal_note}} until the AI note is written at send time.
    body: Mapped[str] = mapped_column(Text)
    personalize: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    personalized: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    prompt_id: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    to_address: Mapped[str] = mapped_column(String(320))
    from_address: Mapped[str | None] = mapped_column(String(320))
    provider_message_id: Mapped[str | None] = mapped_column(String(100))
    # Outbound email only: replies go to reply+<token>@INBOUND_EMAIL_DOMAIN.
    reply_token: Mapped[str | None] = mapped_column(String(32))
    send_after: Mapped[datetime | None]
    sent_at: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(String(500))
    sent_by_user_id: Mapped[uuid.UUID | None]
    # Inbound only.
    label: Mapped[ReplyLabel | None] = mapped_column(_enum(ReplyLabel, "message_label", 20))
    label_confidence: Mapped[float | None] = mapped_column(Float)
    label_source: Mapped[LabelSource | None] = mapped_column(
        _enum(LabelSource, "message_label_source", 10)
    )
    label_reason: Mapped[str | None] = mapped_column(String(200))

    thread: Mapped[OutreachThread] = relationship(
        primaryjoin="OutreachMessage.thread_id == OutreachThread.id",
        foreign_keys="OutreachMessage.thread_id",
        lazy="raise",
    )


class AgencySmsNumber(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """Every number an agency has texted from. Incoming texts to any of them, including an
    old one, reach that agency (so a STOP still works after a number change), and a number
    never moves to another agency."""

    __tablename__ = "agency_sms_numbers"
    __table_args__ = (UniqueConstraint("number", name="uq_agency_sms_numbers_number"),)

    number: Mapped[str] = mapped_column(String(20))
    # When the agency switched to another number. It still routes here.
    released_at: Mapped[datetime | None]


class ContactSuppression(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """An address the agency must not contact on a channel. Checked on every send, so a later
    import or a duplicate candidate with the same number can't bring it back. Only the
    candidate (START, or a recruiter correcting an AI reading) lifts it."""

    __tablename__ = "contact_suppressions"
    __table_args__ = (
        same_agency_fk("contact_suppressions", "message_id", "outreach_messages"),
        Index(
            "uq_contact_suppressions_active",
            "agency_id",
            "channel",
            "address",
            unique=True,
            postgresql_where=text("lifted_at IS NULL"),
        ),
    )

    channel: Mapped[Channel] = mapped_column(_enum(Channel, "suppression_channel", 10))
    address: Mapped[str] = mapped_column(String(320))
    reason: Mapped[SuppressionReason] = mapped_column(
        _enum(SuppressionReason, "suppression_reason", 20)
    )
    # The message that asked for it, when there is one.
    message_id: Mapped[uuid.UUID | None]
    # Candidates whose consent this block cleared; a recruiter's correction restores only these.
    cleared_candidate_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), default=list, server_default=text("'{}'::uuid[]")
    )
    lifted_at: Mapped[datetime | None]
