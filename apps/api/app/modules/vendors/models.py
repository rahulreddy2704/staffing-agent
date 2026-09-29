from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped


class Vendor(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A staffing vendor that posts requirements (BS2). Found by email domain, else by name."""

    __tablename__ = "vendors"
    __table_args__ = (
        CheckConstraint("tier BETWEEN 1 AND 3", name="tier_range"),
        CheckConstraint("response_rate BETWEEN 0 AND 1", name="response_rate_range"),
        UniqueConstraint("agency_id", "id", name="uq_vendors_agency_id_id"),
        UniqueConstraint("agency_id", "company_key", name="uq_vendors_agency_company_key"),
        # Free-mail domains are never stored, so a domain names one vendor.
        Index(
            "uq_vendors_agency_domain",
            "agency_id",
            "domain",
            unique=True,
            postgresql_where=text("domain IS NOT NULL"),
        ),
    )

    company: Mapped[str] = mapped_column(String(200))
    # normalize.company_key(company): "Nimbusly Systems, Inc." and "nimbusly systems" match.
    company_key: Mapped[str] = mapped_column(String(200))
    domain: Mapped[str | None] = mapped_column(String(253))
    # [{"name": ..., "email": ...}]: the recruiters seen posting for this vendor.
    contacts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'")
    )
    # 1 = works directly with the end client; 3 = several layers away. Set by a recruiter.
    tier: Mapped[int | None] = mapped_column(SmallInteger)
    # Share of submissions the vendor answered (for BS6 to fill); BS2 never writes it.
    response_rate: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    notes: Mapped[str | None] = mapped_column(Text)
