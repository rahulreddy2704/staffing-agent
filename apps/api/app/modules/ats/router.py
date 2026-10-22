"""ATS integration API routes."""

import uuid

from fastapi import APIRouter, Response

from app.core.tenancy import Tenant, TenantAdmin
from app.events.activity import log_activity
from app.modules.ats import service
from app.modules.ats.schemas import (
    ATSConnectionCreateIn,
    ATSConnectionListOut,
    ATSConnectionOut,
    ATSConnectionUpdateIn,
    ATSHealthCheckOut,
    ATSRunListOut,
    ATSRunOut,
)
from app.modules.auth.access import recruitment_only

router = APIRouter(tags=["ats"], prefix="/ats")


@router.get("/catalog")
def get_catalog(tenant: Tenant) -> dict:
    """Get available ATS providers."""
    return {"providers": service.catalog_providers()}


@router.get("/connections", dependencies=[recruitment_only])
def list_connections(tenant: Tenant) -> ATSConnectionListOut:
    """List ATS connections."""
    connections = service.list_connections(tenant)
    return ATSConnectionListOut(items=[ATSConnectionOut.model_validate(c) for c in connections])


@router.post("/connections", status_code=201, dependencies=[recruitment_only])
def create_connection(data: ATSConnectionCreateIn, tenant: TenantAdmin) -> ATSConnectionOut:
    """Create ATS connection."""
    connection = service.create_connection(tenant, data)
    return ATSConnectionOut.model_validate(connection)


@router.get("/connections/{connection_id}", dependencies=[recruitment_only])
def get_connection(connection_id: uuid.UUID, tenant: Tenant) -> ATSConnectionOut:
    """Get ATS connection."""
    connection = service.get_connection(tenant, connection_id)
    return ATSConnectionOut.model_validate(connection)


@router.patch("/connections/{connection_id}", dependencies=[recruitment_only])
def update_connection(
    connection_id: uuid.UUID, data: ATSConnectionUpdateIn, tenant: TenantAdmin
) -> ATSConnectionOut:
    """Update ATS connection."""
    connection = service.update_connection(tenant, connection_id, data)
    return ATSConnectionOut.model_validate(connection)


@router.delete("/connections/{connection_id}", status_code=204, dependencies=[recruitment_only])
def delete_connection(connection_id: uuid.UUID, tenant: TenantAdmin) -> Response:
    """Delete ATS connection."""
    service.delete_connection(tenant, connection_id)
    return Response(status_code=204)


@router.post("/connections/{connection_id}/test", dependencies=[recruitment_only])
def test_connection(connection_id: uuid.UUID, tenant: Tenant) -> ATSHealthCheckOut:
    """Test ATS connection."""
    ok, message = service.test_connection(tenant, connection_id)
    return ATSHealthCheckOut(ok=ok, message=message)


@router.post("/connections/{connection_id}/run", status_code=202, dependencies=[recruitment_only])
def run_connection(connection_id: uuid.UUID, tenant: Tenant) -> dict:
    """Queue manual sync for connection."""
    from app.core.db import run_after_commit
    from app.modules.ats.tasks import run_ats_sync

    connection = service.get_connection(tenant, connection_id)
    run_after_commit(
        tenant.db, lambda: run_ats_sync.delay(str(tenant.agency_id), str(connection.id))
    )
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="ats.sync_requested",
        entity_type="ats_connection",
        entity_id=connection.id,
    )
    tenant.db.commit()
    return {"queued": True}


@router.get("/connections/{connection_id}/runs", dependencies=[recruitment_only])
def list_runs(connection_id: uuid.UUID, tenant: Tenant) -> ATSRunListOut:
    """List sync runs for connection."""
    runs = service.list_runs(tenant, connection_id)
    return ATSRunListOut(items=[ATSRunOut.model_validate(r) for r in runs])
