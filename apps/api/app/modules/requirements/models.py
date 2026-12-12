"""Tables of the requirement intake gate (BS8).

A GateDecision is written for every posting the gate did not let through (and, in observe mode,
for every posting it would have blocked). It holds the fingerprint, the reason and the times,
never the posting text. The purge deletes these rows after GATE_REJECT_TTL_DAYS.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk

# observed: observe mode would have blocked it, and it was ingested anyway.
# held: enforce mode; waits for a bench change (empty bench, BS8b). rejected: enforce mode; blocked.
GATE_STATUSES = ("observed", "rejected", "held")
GATE_MODES = ("observe", "enforce")
# Statuses that keep a posting out of intake for good (or until the re-check).
BLOCKING_STATUSES = ("rejected", "held")


class GateDecision(UUIDPrimaryKey, TenantScoped, Base):
    __tablename__ = "gate_decisions"
    __table_args__ = (
        UniqueConstraint("agency_id", "raw_posting_id", name="uq_gate_decisions_raw_posting"),
        same_agency_fk("gate_decisions", "source_id", "sources"),
        same_agency_fk("gate_decisions", "raw_posting_id", "raw_postings"),
        CheckConstraint(f"status IN {GATE_STATUSES}", name="status_values"),
        CheckConstraint(f"mode IN {GATE_MODES}", name="mode_values"),
        Index("ix_gate_decisions_agency_expires", "agency_id", "expires_at"),
    )

    source_id: Mapped[uuid.UUID]
    raw_posting_id: Mapped[uuid.UUID]
    fingerprint: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(10))
    mode: Mapped[str] = mapped_column(String(10))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
