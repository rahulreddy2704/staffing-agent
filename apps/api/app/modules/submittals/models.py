"""Submittal packs (C6): the client-ready resume and write-up for one submission.

A pack belongs to a submission (BS5's table, status `pending_approval` until approved and
sent), so status tracking, rule 18 and the vendor-email sender are BS5's. The pack holds what
the client sees: the resume content (agency template, no contact details) and the write-up,
both as JSONB so the recruiter's edits are kept, and who approved it and how it went out.
"""

import hashlib
import json
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, Enum, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk


class WriteupMode(StrEnum):
    # Claude wrote the "why this candidate fits" lines (each traced to the resume or screen).
    AI = "ai"
    # Built from the data alone (no API key, or the call failed).
    RULES = "rules"


class Delivery(StrEnum):
    # Emailed to the client contact from the approver's mailbox.
    EMAIL = "email"
    # Downloaded for a client portal or VMS; marked sent on approval.
    DOWNLOAD = "download"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class SubmittalPack(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "submittal_packs"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_submittal_packs_agency_id_id"),
        UniqueConstraint("submission_id", name="uq_submittal_packs_submission"),
        same_agency_fk("submittal_packs", "submission_id", "submissions"),
        same_agency_fk("submittal_packs", "created_by_user_id", "users"),
        same_agency_fk("submittal_packs", "edited_by_user_id", "users"),
        same_agency_fk("submittal_packs", "approved_by_user_id", "users"),
        CheckConstraint(
            "(approved_at IS NULL) = (approved_by_user_id IS NULL)", name="approved_has_user"
        ),
        CheckConstraint("(approved_at IS NULL) = (delivery IS NULL)", name="approved_has_delivery"),
        CheckConstraint("generation_ms >= 0", name="generation_ms_not_negative"),
    )

    submission_id: Mapped[uuid.UUID]
    # The resume in BS4's tailored-content shape, contact details stripped.
    resume_content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Where the resume came from: BS4's approved tailored resume, or the base one reordered.
    resume_source: Mapped[str] = mapped_column(String(20))
    # {fit, skills, rate, availability, work_auth, screening} (writeup.py).
    writeup: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # AI lines the grounding check refused: [{text, reason}], for the recruiter.
    blocked: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    mode: Mapped[WriteupMode] = mapped_column(_enum(WriteupMode, "submittal_writeup_mode", 10))
    warning: Mapped[str | None] = mapped_column(String(300))
    prompt_id: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    # How long building the pack took (C6 Done-when: under 30 seconds).
    generation_ms: Mapped[int]
    generated_at: Mapped[datetime]
    created_by_user_id: Mapped[uuid.UUID | None]
    edited_at: Mapped[datetime | None]
    edited_by_user_id: Mapped[uuid.UUID | None]
    approved_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[uuid.UUID | None]
    delivery: Mapped[Delivery | None] = mapped_column(_enum(Delivery, "submittal_delivery", 10))
    # Why it was rejected in the queue.
    decision_note: Mapped[str | None] = mapped_column(Text)

    @property
    def version(self) -> str:
        """A fingerprint of what the approver reads (the resume and the write-up)."""
        data = json.dumps([self.resume_content, self.writeup], sort_keys=True, default=str)
        return hashlib.sha256(data.encode()).hexdigest()[:16]
