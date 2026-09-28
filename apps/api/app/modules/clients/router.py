import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.tenancy import Tenant
from app.modules.clients import service
from app.modules.clients.schemas import ClientCreateIn, ClientListOut, ClientOut, ClientUpdateIn

router = APIRouter(prefix="/clients", tags=["clients"])


@router.get("")
def list_clients(
    tenant: Tenant,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> ClientListOut:
    return ClientListOut(
        items=[ClientOut.model_validate(c) for c in service.list_clients(tenant, q, limit)]
    )


@router.post("", status_code=201)
def create_client(data: ClientCreateIn, tenant: Tenant) -> ClientOut:
    return ClientOut.model_validate(service.create_client(tenant, data))


@router.get("/{client_id}")
def get_client(client_id: uuid.UUID, tenant: Tenant) -> ClientOut:
    return ClientOut.model_validate(service.get_client(tenant, client_id))


@router.patch("/{client_id}")
def update_client(client_id: uuid.UUID, data: ClientUpdateIn, tenant: Tenant) -> ClientOut:
    return ClientOut.model_validate(service.update_client(tenant, client_id, data))
