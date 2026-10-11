"""ATS service logic."""

import uuid

from sqlalchemy import delete, select

from app.core.errors import NotFoundError
from app.core.secrets import encrypt_secret
from app.core.tenancy import Tenant
from app.modules.ats.adapters import build_adapter, catalog
from app.modules.ats.models import AtsConnection, ATSConnectionStatus, AtsRun
from app.modules.ats.schemas import ATSConnectionCreateIn, ATSConnectionUpdateIn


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
        raise ValueError(f"ATS connection for {data.provider} already exists")

    conn = AtsConnection(
        agency_id=tenant.agency_id,
        provider=data.provider,
        config=data.config or {},
        secret_encrypted=encrypt_secret(data.secret) if data.secret else None,
        status=ATSConnectionStatus.DISCONNECTED,
    )
    tenant.db.add(conn)
    tenant.db.flush()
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

    tenant.db.add(conn)
    tenant.db.flush()
    return conn


def delete_connection(tenant: Tenant, connection_id: uuid.UUID) -> None:
    """Delete ATS connection."""
    get_connection(tenant, connection_id)  # Verify exists and is scoped to this agency
    tenant.db.execute(delete(AtsConnection).where(AtsConnection.id == connection_id))


def test_connection(tenant: Tenant, connection_id: uuid.UUID) -> tuple[bool, str]:
    """Test ATS connection health check."""
    conn = get_connection(tenant, connection_id)
    try:
        adapter = build_adapter(conn.provider, conn.config, conn.secret_encrypted)
        ok, message = adapter.health_check()
        if ok:
            conn.status = ATSConnectionStatus.CONNECTED
        else:
            conn.status = ATSConnectionStatus.FAILED
            conn.last_error = message
        tenant.db.add(conn)
        tenant.db.flush()
        return ok, message
    except Exception as e:
        conn.status = ATSConnectionStatus.FAILED
        conn.last_error = str(e)
        tenant.db.add(conn)
        tenant.db.flush()
        return False, str(e)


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
