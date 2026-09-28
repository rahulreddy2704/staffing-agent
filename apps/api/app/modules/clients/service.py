"""Client companies. No HTTP here."""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.candidates.normalize import company_key
from app.modules.clients.models import Client
from app.modules.clients.schemas import ClientCreateIn, ClientUpdateIn


def name_key(name: str) -> str:
    """'Acme Corp.' and 'ACME Corporation' share a key; a name of only punctuation keeps it."""
    return company_key(name) or name.strip().lower()[:200]


def find_by_name(db: Session, name: str) -> Client | None:
    return db.scalar(select(Client).where(Client.name_key == name_key(name)))


def list_clients(tenant: TenantContext, q: str | None = None, limit: int = 100) -> list[Client]:
    stmt = select(Client).order_by(Client.name, Client.id).limit(limit)
    if q and q.strip():
        stmt = stmt.where(Client.name.icontains(q.strip(), autoescape=True))
    return list(tenant.db.scalars(stmt))


def get_client(tenant: TenantContext, client_id: uuid.UUID) -> Client:
    client = tenant.db.get(Client, client_id)
    if client is None:
        raise NotFoundError("Client not found.")
    return client


def _commit(db: Session, name: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        diag = getattr(exc.orig, "diag", None)
        if getattr(diag, "constraint_name", None) == "uq_clients_agency_name_key":
            raise ConflictError(f"A client named like “{name}” already exists.") from None
        raise


def create_client(tenant: TenantContext, data: ClientCreateIn) -> Client:
    existing = find_by_name(tenant.db, data.name)
    if existing is not None:
        raise ConflictError(f"A client named like “{data.name}” already exists: {existing.name}.")
    client = Client(
        id=uuid.uuid4(),
        name=data.name,
        name_key=name_key(data.name),
        website=data.website or None,
        contacts=[contact.model_dump(exclude_none=True) for contact in data.contacts],
        notes=data.notes or None,
    )
    tenant.db.add(client)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="client.created",
        entity_type="client",
        entity_id=client.id,
        metadata={"name": client.name},
    )
    _commit(tenant.db, data.name)
    return client


def update_client(tenant: TenantContext, client_id: uuid.UUID, data: ClientUpdateIn) -> Client:
    client = get_client(tenant, client_id)
    changes = {}
    for field in data.model_fields_set:
        value = getattr(data, field)
        if field == "contacts":
            value = [contact.model_dump(exclude_none=True) for contact in value or []]
        elif isinstance(value, str):
            value = value or None
        if field == "name" and not value:
            continue
        if getattr(client, field) != value:
            changes[field] = value
    if not changes:
        return client
    for field, value in changes.items():
        setattr(client, field, value)
    if "name" in changes:
        client.name_key = name_key(client.name)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="client.updated",
        entity_type="client",
        entity_id=client.id,
        metadata={"fields": sorted(changes)},
    )
    _commit(tenant.db, client.name)
    return client
