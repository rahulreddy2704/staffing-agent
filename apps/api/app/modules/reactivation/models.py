"""Reactivation (C10): "are you open to roles?" campaigns, one recipient per candidate (with the
personal availability link), and the candidate data each answer changed."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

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
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk
from app.modules.outreach.models import NEW_TOKEN, Channel


class CampaignStatus(StrEnum):
    DRAFT = "draft"  # nothing sent yet
    ACTIVE = "active"  # at least one batch went out
    CLOSED = "closed"  # no more batches


class Response(StrEnum):
    OPEN = "open"  # confirmed they're open to roles
    NOT_LOOKING = "not_looking"  # snoozed
    OPTED_OUT = "opted_out"  # asked us to stop


class ChangeSource(StrEnum):
    LINK = "link"  # typed by the candidate on their availability page
    REPLY_RULES = "reply_rules"  # read from a text or email reply by fixed patterns
    REPLY_AI = "reply_ai"  # read from a reply by the AI, quote checked against the reply
    RECRUITER = "recruiter"  # accepted by a recruiter


class ChangeStatus(StrEnum):
    APPLIED = "applied"
    PENDING = "pending"  # waits for a recruiter to accept or dismiss
    ACCEPTED = "accepted"
    DISMISSED = "dismissed"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class Campaign(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "reactivation_campaigns"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_reactivation_campaigns_agency_id_id"),
        same_agency_fk("reactivation_campaigns", "created_by_user_id", "users"),
        CheckConstraint("months BETWEEN 1 AND 60", name="months_range"),
        CheckConstraint("batch_size BETWEEN 1 AND 50", name="batch_size_range"),
        CheckConstraint("channel_mode IN ('auto', 'sms', 'email')", name="channel_mode_values"),
        Index("ix_reactivation_campaigns_agency_created", "agency_id", "created_at"),
    )

    name: Mapped[str] = mapped_column(String(120))
    # Candidates not contacted (or added) in this many months.
    months: Mapped[int]
    # Empty: every open client job order. Ids are checked against the agency's jobs on save.
    job_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), default=list, server_default=text("'{}'::uuid[]")
    )
    channel_mode: Mapped[str] = mapped_column(String(10))
    # Null: the built-in wording (campaigns.DEFAULT_*).
    sms_body: Mapped[str | None] = mapped_column(Text)
    email_subject: Mapped[str | None] = mapped_column(String(200))
    email_body: Mapped[str | None] = mapped_column(Text)
    batch_size: Mapped[int]
    status: Mapped[CampaignStatus] = mapped_column(
        _enum(CampaignStatus, "reactivation_campaign_status", 10),
        default=CampaignStatus.DRAFT,
        server_default=CampaignStatus.DRAFT.value,
    )
    created_by_user_id: Mapped[uuid.UUID | None]
    closed_at: Mapped[datetime | None]


class Recipient(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A candidate a campaign message went to. The token is the key to their /a/<token> page."""

    __tablename__ = "reactivation_recipients"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_reactivation_recipients_agency_id_id"),
        UniqueConstraint("token", name="uq_reactivation_recipients_token"),
        UniqueConstraint("message_id", name="uq_reactivation_recipients_message_id"),
        UniqueConstraint(
            "campaign_id", "candidate_id", name="uq_reactivation_recipients_campaign_candidate"
        ),
        same_agency_fk("reactivation_recipients", "campaign_id", "reactivation_campaigns"),
        same_agency_fk("reactivation_recipients", "candidate_id", "candidates"),
        same_agency_fk("reactivation_recipients", "message_id", "outreach_messages"),
        CheckConstraint("(response IS NULL) = (responded_at IS NULL)", name="response_has_time"),
        Index("ix_reactivation_recipients_agency_candidate", "agency_id", "candidate_id"),
        Index("ix_reactivation_recipients_agency_campaign", "agency_id", "campaign_id"),
    )

    campaign_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    # The outreach message that carries the link (and whose thread replies come back in).
    message_id: Mapped[uuid.UUID]
    token: Mapped[str] = mapped_column(String(32), server_default=text(NEW_TOKEN))
    channel: Mapped[Channel] = mapped_column(_enum(Channel, "reactivation_channel", 10))
    # [{"job_id": ..., "title": ..., "score": 74}]: the open jobs they fit when it was sent.
    fit_jobs: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    best_score: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    expires_at: Mapped[datetime]
    opened_at: Mapped[datetime | None]
    replied_at: Mapped[datetime | None]
    response: Mapped[Response | None] = mapped_column(
        _enum(Response, "reactivation_response", 12)
    )
    responded_at: Mapped[datetime | None]
    # "Not looking right now": left out of later campaigns until then.
    snoozed_until: Mapped[datetime | None]


class Change(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One candidate field an answer changed, or proposes to change (pending a recruiter)."""

    __tablename__ = "reactivation_changes"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_reactivation_changes_agency_id_id"),
        same_agency_fk("reactivation_changes", "recipient_id", "reactivation_recipients"),
        same_agency_fk("reactivation_changes", "candidate_id", "candidates"),
        same_agency_fk("reactivation_changes", "message_id", "outreach_messages"),
        same_agency_fk("reactivation_changes", "decided_by_user_id", "users"),
        CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0 AND 1", name="confidence_range"
        ),
        Index(
            "ix_reactivation_changes_agency_candidate",
            "agency_id",
            "candidate_id",
            "created_at",
        ),
        Index("ix_reactivation_changes_agency_status", "agency_id", "status"),
    )

    recipient_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    # The reply it was read from (null for the link).
    message_id: Mapped[uuid.UUID | None]
    # availability, rate, work_authorization, location, relocation_ok, tax_terms_ok, resume.
    field: Mapped[str] = mapped_column(String(30))
    old_value: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    new_value: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    source: Mapped[ChangeSource] = mapped_column(_enum(ChangeSource, "reactivation_source", 20))
    confidence: Mapped[float | None] = mapped_column(Float)
    # The words of the reply the value was read from.
    evidence: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ChangeStatus] = mapped_column(
        _enum(ChangeStatus, "reactivation_change_status", 10)
    )
    decided_by_user_id: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None]
