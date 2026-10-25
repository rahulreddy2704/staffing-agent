"""The vendor step before Apply on a requirement: confirm the role is still open (mockup B)."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk


class VendorContactStatus(StrEnum):
    NOT_CONTACTED = "not_contacted"
    EMAILED = "emailed"  # the recruiter sent the message from their own mailbox
    REPLIED = "replied"  # the vendor answered; the recruiter recorded it
    CONFIRMED_OPEN = "confirmed_open"  # the role is open: Apply unlocks


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class VendorContact(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One row per requirement, created when the recruiter first opens the vendor step."""

    __tablename__ = "vendor_contacts"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_vendor_contacts_agency_id_id"),
        UniqueConstraint("agency_id", "job_id", name="uq_vendor_contacts_agency_job"),
        same_agency_fk("vendor_contacts", "job_id", "job_orders"),
        same_agency_fk("vendor_contacts", "confirmed_by_user_id", "users"),
        CheckConstraint(
            "(status = 'confirmed_open') = (confirmed_at IS NOT NULL)",
            name="confirmed_has_time",
        ),
        CheckConstraint(
            "status = 'not_contacted' OR emailed_at IS NOT NULL",
            name="contacted_has_time",
        ),
    )

    job_id: Mapped[uuid.UUID]
    status: Mapped[VendorContactStatus] = mapped_column(
        _enum(VendorContactStatus, "vendor_contact_status", 20),
        default=VendorContactStatus.NOT_CONTACTED,
    )
    # The message the recruiter sent, kept as sent.
    sent_subject: Mapped[str | None] = mapped_column(String(300))
    sent_body: Mapped[str | None] = mapped_column(Text)
    emailed_at: Mapped[datetime | None]
    reply_note: Mapped[str | None] = mapped_column(String(1000))
    replied_at: Mapped[datetime | None]
    confirmed_at: Mapped[datetime | None]
    confirmed_by_user_id: Mapped[uuid.UUID | None]
