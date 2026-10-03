"""Pre-screens (C5): a short chat a candidate takes at a public /s/<token> link, and its
transcript.

The script, the candidate's structured answers and the result are JSONB on the screen; each
message in the chat is a PrescreenTurn, numbered so the order is exact.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, Enum, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk
from app.modules.outreach.models import NEW_TOKEN


class PrescreenStatus(StrEnum):
    # The link is out (or about to be); the candidate can answer.
    ACTIVE = "active"
    COMPLETED = "completed"
    # A knockout rule closed it early (rate far above the max, no work authorization).
    KNOCKED_OUT = "knocked_out"
    # The candidate said they're no longer interested.
    DECLINED = "declined"
    EXPIRED = "expired"
    # The link couldn't be sent (opted out, no consent, do not use).
    CANCELLED = "cancelled"


CLOSED_FOR_GOOD = (PrescreenStatus.COMPLETED, PrescreenStatus.KNOCKED_OUT, PrescreenStatus.DECLINED)


class TurnRole(StrEnum):
    ASSISTANT = "assistant"
    CANDIDATE = "candidate"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class Prescreen(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "prescreens"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_prescreens_agency_id_id"),
        UniqueConstraint("token", name="uq_prescreens_token"),
        same_agency_fk("prescreens", "job_id", "job_orders"),
        same_agency_fk("prescreens", "candidate_id", "candidates"),
        same_agency_fk("prescreens", "thread_id", "outreach_threads"),
        same_agency_fk("prescreens", "source_message_id", "outreach_messages"),
        same_agency_fk("prescreens", "link_message_id", "outreach_messages"),
        CheckConstraint("fit_score IS NULL OR fit_score BETWEEN 0 AND 100", name="score_range"),
        Index("ix_prescreens_agency_job", "agency_id", "job_id", "candidate_id"),
        # One open screen per candidate and job.
        Index(
            "uq_prescreens_active",
            "agency_id",
            "candidate_id",
            "job_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    job_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    # The conversation the link goes out in, and the "interested" reply that started it.
    thread_id: Mapped[uuid.UUID]
    source_message_id: Mapped[uuid.UUID | None]
    link_message_id: Mapped[uuid.UUID | None]
    # 128 random bits, the only key to the public page (lookup_prescreen_link).
    token: Mapped[str] = mapped_column(String(32), server_default=text(NEW_TOKEN))
    status: Mapped[PrescreenStatus] = mapped_column(
        _enum(PrescreenStatus, "prescreen_status", 20), default=PrescreenStatus.ACTIVE
    )
    expires_at: Mapped[datetime]
    # [{key, kind, text, skill?, options}]; empty until the link task builds it.
    questions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # {question key: {text, value, follow_ups, rating?, evidence?, concern?}}
    answers: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    current_index: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    fit_score: Mapped[int | None]
    red_flags: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    summary: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    knockouts: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # Why the link wasn't sent (an outreach BlockReason), for a cancelled screen.
    block_reason: Mapped[str | None] = mapped_column(String(30))
    # The prompt and model that wrote the skill questions; null when the rules did.
    prompt_id: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]


class PrescreenTurn(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "prescreen_turns"
    __table_args__ = (
        UniqueConstraint("prescreen_id", "position", name="uq_prescreen_turns_position"),
        same_agency_fk("prescreen_turns", "prescreen_id", "prescreens"),
        Index("ix_prescreen_turns_agency_prescreen", "agency_id", "prescreen_id", "position"),
    )

    prescreen_id: Mapped[uuid.UUID]
    position: Mapped[int]
    role: Mapped[TurnRole] = mapped_column(_enum(TurnRole, "prescreen_turn_role", 10))
    question_key: Mapped[str | None] = mapped_column(String(40))
    body: Mapped[str] = mapped_column(Text)
