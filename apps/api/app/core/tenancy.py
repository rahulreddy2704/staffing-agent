"""Multi-tenancy: every database session belongs to exactly one agency.

Two layers keep agencies apart:

1. ORM layer (this module). A tenant session carries its agency_id in `session.info`.
   SQLAlchemy events add `agency_id = <current agency>` to every ORM SELECT/UPDATE/DELETE on
   tenant models (lazy loads and refreshes included), stamp agency_id on new rows, and refuse
   rows, statements and attached objects that belong to another agency. A session with no
   tenant raises instead of returning every agency's rows.
2. Database layer (Postgres row-level security). Each transaction sets `app.agency_id`, and
   the policies from migrations/rls.py hide other agencies' rows even from raw SQL. The app
   connects as a role that is not superuser, not BYPASSRLS and owns no tables, so nothing it
   runs can switch the policies off.

Use `tenant_session()` (or the `Tenant` dependency in routers) everywhere. The only way to
read across agencies is `cross_tenant_lookup()`, which calls one of the narrow SECURITY
DEFINER functions created in migrations (login by email, invite by token) to find the tenant.
"""

import re
import uuid
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import ForeignKey, ForeignKeyConstraint, Row, event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import (
    Mapped,
    ORMExecuteState,
    Session,
    SessionTransaction,
    mapped_column,
    sessionmaker,
    with_loader_criteria,
)

from app.ai.audit import set_scope
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.security import InvalidAccessToken, Role, decode_access_token
from app.events.actor import Actor


class TenantIsolationError(RuntimeError):
    """Code tried to read or write tenant data without the right tenant."""


# The agency of the latest tenant query in this thread or task. Code with no session in hand
# (the LLM client's usage limit) reads it to find out whose call this is.
current_agency_id: ContextVar[uuid.UUID | None] = ContextVar("current_agency_id", default=None)


class TenantRoot:
    """Mixin for the agencies table, whose own `id` is the tenant key."""

    # Declared here (not via UUIDPrimaryKey) so the tenant filter below can reference cls.id.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class TenantScoped:
    """Mixin for every table owned by an agency."""

    agency_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agencies.id", ondelete="CASCADE"), index=True
    )


def same_agency_fk(table: str, column: str, target: str) -> ForeignKeyConstraint:
    """A reference from one tenant table to another that can't cross agencies.

    Postgres foreign-key checks ignore row-level security, so a plain FK to `target.id` would
    accept another agency's id. `(agency_id, column) -> target(agency_id, id)` can't; the
    target needs UNIQUE (agency_id, id). Pair it with an explicit relationship() primaryjoin.
    """
    return ForeignKeyConstraint(
        ["agency_id", column],
        [f"{target}.agency_id", f"{target}.id"],
        name=f"fk_{table}_{column}_same_agency",
    )


_SessionFactory = sessionmaker(expire_on_commit=False)


def tenant_session(agency_id: uuid.UUID) -> Session:
    """A session that can only see and write `agency_id`'s data. It also sets the AI scope, so
    model calls made under it are attributed to this agency (see app/ai/audit.py)."""
    set_scope(agency_id)
    return _SessionFactory(bind=get_engine(), info={"agency_id": agency_id})


_LOOKUP_FUNCTION = re.compile(r"lookup_[a-z_]+")


def cross_tenant_lookup(function: str, *args: Any) -> Row[Any] | None:
    """Call a SECURITY DEFINER lookup function and return its first row (or None).

    These functions are the only reads that cross agencies. Each takes a key known before
    login (an email, a token hash) and returns just enough to find the tenant; the caller
    then switches to tenant_session(). New ones are created in migrations.
    """
    rows = _lookup(function, args, first_only=True)
    return rows[0] if rows else None


def cross_tenant_lookup_all(function: str, *args: Any) -> list[Row[Any]]:
    """Every row of a SECURITY DEFINER lookup function, e.g. the sources due to run across
    agencies (lookup_due_sources). Same rules as cross_tenant_lookup: ids only, then
    tenant_session() per agency."""
    return _lookup(function, args, first_only=False)


def _lookup(function: str, args: tuple[Any, ...], *, first_only: bool) -> list[Row[Any]]:
    if not _LOOKUP_FUNCTION.fullmatch(function):
        raise ValueError(f"not a lookup function: {function!r}")
    params = {f"arg{i}": value for i, value in enumerate(args)}
    placeholders = ", ".join(f":{name}" for name in params)
    with get_engine().connect() as conn:
        result = conn.execute(text(f"SELECT * FROM {function}({placeholders})"), params)
        if first_only:
            row = result.first()
            return [row] if row is not None else []
        return list(result.all())


def _is_tenant_model(cls: type) -> bool:
    return issubclass(cls, TenantScoped | TenantRoot)


def _tenant_key(obj: Any) -> Any:
    return obj.agency_id if isinstance(obj, TenantScoped) else obj.id


def _tenant_column(cls: type) -> Any:
    return cls.agency_id if issubclass(cls, TenantScoped) else cls.id


def _assigned_columns(state: ORMExecuteState) -> set[str]:
    """Column names an ORM UPDATE sets, from .values() and from bulk parameter lists."""
    stmt: Any = state.statement
    keys = [getattr(key, "key", key) for key in (getattr(stmt, "_values", None) or {})]
    keys += [getattr(key, "key", key) for key, _ in (getattr(stmt, "_ordered_values", None) or ())]
    params = state.parameters
    rows = params if isinstance(params, list) else [params] if isinstance(params, dict) else []
    for row in rows:
        keys += list(row)
    return {str(key) for key in keys}


@event.listens_for(Session, "do_orm_execute")
def _scope_statement(state: ORMExecuteState) -> None:
    tenant_mappers = [m for m in state.all_mappers if _is_tenant_model(m.class_)]
    if not tenant_mappers:
        return
    agency_id = state.session.info.get("agency_id")
    if agency_id is None:
        raise TenantIsolationError("Query on tenant data without a tenant. Use tenant_session().")
    current_agency_id.set(agency_id)
    if state.is_insert:
        raise TenantIsolationError("Add tenant rows with session.add(); insert() skips the checks.")
    if state.is_update or state.is_delete:
        target = state.bind_mapper.class_ if state.bind_mapper else tenant_mappers[0].class_
        if state.is_update and "agency_id" in _assigned_columns(state):
            raise TenantIsolationError("A row's agency_id can't be changed.")
        if isinstance(state.parameters, list):
            # Bulk UPDATE by primary key matches rows by id alone, not by the tenant filter.
            raise TenantIsolationError(
                "Bulk update by primary key isn't tenant-scoped; use update().where() or "
                "modify loaded objects."
            )
        # An explicit WHERE as well as the loader criteria below.
        state.statement = state.statement.where(_tenant_column(target) == agency_id)
    # Applied to lazy loads and refreshes too: an object created in this session may point at
    # another agency's id, and its relationship load must not follow it.
    state.statement = state.statement.options(
        with_loader_criteria(
            TenantScoped, lambda cls: cls.agency_id == agency_id, include_aliases=True
        ),
        with_loader_criteria(TenantRoot, lambda cls: cls.id == agency_id, include_aliases=True),
    )


@event.listens_for(Session, "before_attach")
def _guard_attach(session: Session, instance: Any) -> None:
    """Refuse objects from another agency's session (add/merge), before they're usable."""
    if not _is_tenant_model(type(instance)):
        return
    key = _tenant_key(instance)
    if key is not None and key != session.info.get("agency_id"):
        raise TenantIsolationError(f"{type(instance).__name__} belongs to a different agency")


@event.listens_for(Session, "before_flush")
def _guard_writes(session: Session, flush_context: Any, instances: Any) -> None:
    agency_id = session.info.get("agency_id")
    for obj in session.new:
        if not _is_tenant_model(type(obj)):
            continue
        if agency_id is None:
            raise TenantIsolationError(f"Cannot write {type(obj).__name__} without a tenant")
        if isinstance(obj, TenantScoped) and obj.agency_id is None:
            obj.agency_id = agency_id
        if _tenant_key(obj) != agency_id:
            raise TenantIsolationError(f"{type(obj).__name__} belongs to a different agency")
    for obj in (*session.dirty, *session.deleted):
        if _is_tenant_model(type(obj)) and _tenant_key(obj) != agency_id:
            raise TenantIsolationError(f"{type(obj).__name__} belongs to a different agency")


@event.listens_for(Session, "after_begin")
def _set_rls_context(session: Session, transaction: SessionTransaction, conn: Connection) -> None:
    # Transaction-local (is_local = true), so a pooled connection never carries it over.
    agency_id = session.info.get("agency_id")
    conn.execute(
        text("SELECT set_config('app.agency_id', :agency_id, true)"),
        {"agency_id": str(agency_id) if agency_id else ""},
    )


@dataclass(frozen=True, slots=True)
class TenantContext:
    """The signed-in user and a session bound to their agency, for one request."""

    db: Session
    agency_id: uuid.UUID
    user_id: uuid.UUID
    role: Role

    @property
    def actor(self) -> Actor:
        return Actor.user(self.user_id)

    @property
    def is_admin(self) -> bool:
        return self.role in (Role.OWNER, Role.ADMIN)


_bearer = HTTPBearer(auto_error=False, description="Access token (the web app uses a cookie)")


def get_tenant(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Iterator[TenantContext]:
    """FastAPI dependency: authenticate the request and open a session for its agency."""
    # Imported here because the auth models are themselves built on this module.
    from app.modules.auth.models import User

    settings = get_settings()
    token = (
        credentials.credentials
        if credentials
        else request.cookies.get(settings.session_cookie_name)
    )
    if not token:
        raise AuthenticationError("Not signed in.")
    try:
        claims = decode_access_token(token)
    except InvalidAccessToken:
        raise AuthenticationError("Your session has expired. Please sign in again.") from None

    with tenant_session(claims.agency_id) as db:
        # Scoped by the token's agency: a token whose user isn't in that agency finds nobody.
        user = db.get(User, claims.user_id)
        # A bumped session_version (logout, password change, reset, deactivation) ends the token.
        if user is None or not user.is_active or user.session_version != claims.session_version:
            raise AuthenticationError("Your session has expired. Please sign in again.")
        yield TenantContext(db=db, agency_id=user.agency_id, user_id=user.id, role=user.role)


def require_roles(*roles: Role) -> Callable[..., TenantContext]:
    def dependency(tenant: Annotated[TenantContext, Depends(get_tenant)]) -> TenantContext:
        if tenant.role not in roles:
            raise PermissionDeniedError("You don't have permission to do that.")
        return tenant

    return dependency


Tenant = Annotated[TenantContext, Depends(get_tenant)]
TenantAdmin = Annotated[TenantContext, Depends(require_roles(Role.OWNER, Role.ADMIN))]
