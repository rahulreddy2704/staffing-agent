from typing import Any

from sqlalchemy import String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped


class Client(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A company the agency places candidates with."""

    __tablename__ = "clients"
    __table_args__ = (
        # Target of same-agency foreign keys (see same_agency_fk).
        UniqueConstraint("agency_id", "id", name="uq_clients_agency_id_id"),
        # "Acme Corp." and "ACME Corporation" are one client (see name_key()).
        UniqueConstraint("agency_id", "name_key", name="uq_clients_agency_name_key"),
    )

    name: Mapped[str] = mapped_column(String(200))
    name_key: Mapped[str] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(300))
    # [{"name", "email", "phone", "title"}]; C6 emails submittals to these contacts.
    contacts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    notes: Mapped[str | None] = mapped_column(Text)
