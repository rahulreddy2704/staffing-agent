import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Enum,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk


class ATSProvider(StrEnum):
    BULLHORN = "bullhorn"
    CEIPAL = "ceipal"
    JOBDIVA = "jobdiva"


class ATSConnectionStatus(StrEnum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    FAILED = "failed"


class ATSExternalEntityType(StrEnum):
    CANDIDATE = "candidate"
    JOB = "job"
    SUBMITTAL = "submittal"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class AtsConnection(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """Configured ATS connection for an agency."""

    __tablename__ = "ats_connections"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_ats_connections_agency_id_id"),
        UniqueConstraint("agency_id", "provider", name="uq_ats_connections_agency_provider"),
        CheckConstraint("provider IN ('bullhorn', 'ceipal', 'jobdiva')", name="ck_ats_provider"),
        CheckConstraint("status IN ('connected', 'disconnected', 'failed')", name="ck_ats_status"),
    )

    provider: Mapped[ATSProvider] = mapped_column(_enum(ATSProvider, "ats_provider", 20))
    config: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'"))
    secret_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[ATSConnectionStatus] = mapped_column(
        _enum(ATSConnectionStatus, "ats_connection_status", 20),
        default=ATSConnectionStatus.DISCONNECTED,
        server_default=text("'disconnected'"),
    )
    cursor: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'"))
    last_run_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(1000))


class AtsRun(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One sync run for an ATS connection."""

    __tablename__ = "ats_runs"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_ats_runs_agency_id_id"),
        same_agency_fk("ats_runs", "connection_id", "ats_connections"),
        Index("ix_ats_runs_agency_connection_started", "agency_id", "connection_id", "started_at"),
    )

    connection_id: Mapped[uuid.UUID]
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime]
    pulled_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    pushed_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    error_count: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    error_log: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'"))


class AtsExternalLink(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """Maps local entities to their external ATS ids."""

    __tablename__ = "ats_external_links"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_ats_external_links_agency_id_id"),
        UniqueConstraint(
            "agency_id",
            "provider",
            "entity_type",
            "external_id",
            name="uq_ats_external_links_composite",
        ),
        same_agency_fk("ats_external_links", "connection_id", "ats_connections"),
        CheckConstraint(
            "entity_type IN ('candidate', 'job', 'submittal')", name="ck_ats_entity_type"
        ),
    )

    connection_id: Mapped[uuid.UUID]
    provider: Mapped[ATSProvider] = mapped_column(_enum(ATSProvider, "ats_external_provider", 20))
    entity_type: Mapped[ATSExternalEntityType] = mapped_column(
        _enum(ATSExternalEntityType, "ats_entity_type", 20)
    )
    local_id: Mapped[uuid.UUID]
    external_id: Mapped[str] = mapped_column(String(500))
    last_external_hash: Mapped[str | None] = mapped_column(String(64))
    synced_at: Mapped[datetime] = mapped_column(server_default=func.now())
