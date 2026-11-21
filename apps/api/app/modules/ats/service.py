"""ATS service logic."""

import logging
import uuid

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.core.errors import ConflictError, NotFoundError
from app.core.secrets import encrypt_secret
from app.core.tenancy import Tenant
from app.events.activity import log_activity
from app.modules.ats.adapters import build_adapter, catalog
from app.modules.ats.models import AtsConnection, ATSConnectionStatus, AtsExternalLink, AtsRun
from app.modules.ats.schemas import ATSConnectionCreateIn, ATSConnectionUpdateIn

logger = logging.getLogger(__name__)


def list_connections(tenant: Tenant) -> list[AtsConnection]:
    """List ATS connections for agency."""
    stmt = select(AtsConnection).where(AtsConnection.agency_id == tenant.agency_id)
    return tenant.db.scalars(stmt).all()


def get_connection(tenant: Tenant, connection_id: uuid.UUID) -> AtsConnection:
    """Get one ATS connection."""
    conn = tenant.db.get(AtsConnection, connection_id)
    if conn is None or conn.agency_id != tenant.agency_id:
        raise NotFoundError("ATS connection not found")
    return conn


def create_connection(tenant: Tenant, data: ATSConnectionCreateIn) -> AtsConnection:
    """Create ATS connection."""
    existing = tenant.db.execute(
        select(AtsConnection).where(
            AtsConnection.agency_id == tenant.agency_id,
            AtsConnection.provider == data.provider,
        )
    ).scalar()
    if existing:
        raise ConflictError(f"ATS connection for {data.provider} already exists")

    conn = AtsConnection(
        id=uuid.uuid4(),
        agency_id=tenant.agency_id,
        provider=data.provider,
        config=data.config or {},
        secret_encrypted=encrypt_secret(data.secret) if data.secret else None,
        status=ATSConnectionStatus.DISCONNECTED,
    )
    tenant.db.add(conn)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="ats.created",
        entity_type="ats_connection",
        entity_id=conn.id,
    )
    try:
        tenant.db.commit()
    except IntegrityError:
        tenant.db.rollback()
        raise ConflictError(f"ATS connection for {data.provider} already exists") from None
    return conn


def update_connection(
    tenant: Tenant, connection_id: uuid.UUID, data: ATSConnectionUpdateIn
) -> AtsConnection:
    """Update ATS connection."""
    conn = get_connection(tenant, connection_id)

    if data.config is not None:
        conn.config = data.config
    if data.secret is not None:
        conn.secret_encrypted = encrypt_secret(data.secret)
    conn.status = ATSConnectionStatus.DISCONNECTED
    conn.last_error = None

    tenant.db.add(conn)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="ats.updated",
        entity_type="ats_connection",
        entity_id=conn.id,
    )
    tenant.db.commit()
    return conn


def delete_connection(tenant: Tenant, connection_id: uuid.UUID) -> None:
    """Delete ATS connection."""
    get_connection(tenant, connection_id)  # Verify exists and is scoped to this agency
    tenant.db.execute(delete(AtsExternalLink).where(AtsExternalLink.connection_id == connection_id))
    tenant.db.execute(delete(AtsRun).where(AtsRun.connection_id == connection_id))
    tenant.db.execute(delete(AtsConnection).where(AtsConnection.id == connection_id))
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="ats.deleted",
        entity_type="ats_connection",
        entity_id=connection_id,
    )
    tenant.db.commit()


def test_connection(tenant: Tenant, connection_id: uuid.UUID) -> tuple[bool, str]:
    """Test ATS connection health check."""
    conn = get_connection(tenant, connection_id)
    try:
        adapter = build_adapter(conn.provider, conn.config, conn.secret_encrypted)
        ok, message = adapter.health_check()
    except Exception as e:
        logger.exception("ATS connection %s health check failed", connection_id)
        ok, message = False, f"Connection test failed ({type(e).__name__})"
    conn.status = ATSConnectionStatus.CONNECTED if ok else ATSConnectionStatus.FAILED
    conn.last_error = None if ok else message[:1000]
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="ats.tested",
        entity_type="ats_connection",
        entity_id=conn.id,
        metadata={"ok": ok},
    )
    tenant.db.commit()
    return ok, message


def list_runs(tenant: Tenant, connection_id: uuid.UUID) -> list[AtsRun]:
    """List sync runs for a connection."""
    get_connection(tenant, connection_id)  # Verify exists and is scoped to this agency
    stmt = (
        select(AtsRun)
        .where(
            AtsRun.agency_id == tenant.agency_id,
            AtsRun.connection_id == connection_id,
        )
        .order_by(AtsRun.started_at.desc())
        .limit(50)
    )
    return tenant.db.scalars(stmt).all()


def catalog_providers() -> list[dict]:
    """Get catalog of available ATS providers."""
    return catalog()
