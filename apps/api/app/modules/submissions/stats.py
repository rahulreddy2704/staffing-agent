"""Vendor stats from submissions (BS6): how often a vendor replies, and how many interviews and
placements came through them. No HTTP here.

"Sent" is a submission that went out (applied_at); "responded" is one the vendor moved on
(vendor_responded_at: acknowledged, interview, rejected or placed). A vendor's stored
response_rate (BS2's column) is refreshed whenever one of its submissions goes out or moves.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.submissions.models import Submission
from app.modules.vendors.models import Vendor

_THOUSANDTHS = Decimal("0.001")


def _rate(part: int, whole: int) -> Decimal | None:
    return (Decimal(part) / whole).quantize(_THOUSANDTHS) if whole else None


def refresh_response_rate(db: Session, vendor_id: uuid.UUID) -> None:
    """Recompute the vendor's response rate; the caller logs the submission's activity.
    The vendor row is locked first, so two submissions moving at once can't race."""
    vendor = db.scalar(select(Vendor).where(Vendor.id == vendor_id).with_for_update())
    if vendor is None:
        return
    sent, responded = db.execute(
        select(func.count(), func.count(Submission.vendor_responded_at)).where(
            Submission.vendor_id == vendor_id, Submission.applied_at.is_not(None)
        )
    ).one()
    vendor.response_rate = _rate(responded, sent)


@dataclass(frozen=True, slots=True)
class VendorStats:
    vendor_id: uuid.UUID
    company: str
    sent: int
    responded: int
    interviews: int
    placements: int

    @property
    def response_rate(self) -> Decimal | None:
        return _rate(self.responded, self.sent)


def vendor_stats(db: Session, *, since: datetime, limit: int = 20) -> list[VendorStats]:
    """Per vendor, for submissions sent since `since`: most submissions first."""
    sent = func.count(Submission.id)
    rows = db.execute(
        select(
            Vendor.id,
            Vendor.company,
            sent,
            func.count(Submission.vendor_responded_at),
            func.count(Submission.interviewed_at),
            func.count(Submission.placed_at),
        )
        .join(Vendor, Vendor.id == Submission.vendor_id)
        .where(Submission.applied_at >= since)
        .group_by(Vendor.id, Vendor.company)
        .order_by(sent.desc(), Vendor.company)
        .limit(limit)
    )
    return [VendorStats(*row) for row in rows]
