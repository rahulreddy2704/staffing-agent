"""SQLAlchemy engine, declarative base and shared column mixins.

Sessions are not created here. Use app.core.tenancy.tenant_session() or system_session(),
which bind every session to one agency (or mark it as a deliberate cross-tenant lookup).
"""

import logging
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import DateTime, Engine, MetaData, create_engine, event, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.core.config import get_settings

logger = logging.getLogger(__name__)

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
    }


class UUIDPrimaryKey:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class Timestamps:
    # Fetch server-generated values with RETURNING, so they're readable after the session closes.
    __mapper_args__ = {"eager_defaults": True}

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


_ROLE_CHECK = """
SELECT r.rolsuper, r.rolbypassrls,
       EXISTS (SELECT 1 FROM pg_class c
               WHERE c.relowner = r.oid AND c.relkind IN ('r', 'p')
                 AND c.relnamespace = 'public'::regnamespace)
FROM pg_roles r WHERE r.rolname = current_user
"""


def database_role_problems(dbapi_connection: Any) -> list[str]:
    """Reasons row-level security would not apply to this connection's role (empty if it does)."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute(_ROLE_CHECK)
        superuser, bypass_rls, owns_tables = cursor.fetchone()
    finally:
        cursor.close()
    dbapi_connection.rollback()
    return [
        problem
        for problem, present in (
            ("is a superuser", superuser),
            ("has BYPASSRLS", bypass_rls),
            ("owns tables", owns_tables),
        )
        if present
    ]


def _check_role_on_connect(dbapi_connection: Any, connection_record: Any) -> None:
    # Checked on every new connection, so a database that was down at boot is still checked.
    problems = database_role_problems(dbapi_connection)
    if not problems:
        return
    message = (
        f"The DATABASE_URL role {' and '.join(problems)}, so row-level security does NOT "
        "protect tenant data. Connect as the restricted app role (see .env.example)."
    )
    if get_settings().environment == "production":
        raise RuntimeError(message)
    logger.warning(message)


@lru_cache
def get_engine() -> Engine:
    engine = create_engine(get_settings().database_url, pool_pre_ping=True)
    event.listen(engine, "connect", _check_role_on_connect)
    return engine


def run_after_commit(session: Session, callback: Callable[[], None]) -> None:
    """Run `callback` after the session's transaction commits; drop it if it rolls back.

    Enqueue Celery tasks this way so a worker never looks for a row that isn't committed yet.
    """
    session.info.setdefault("after_commit", []).append(callback)


@event.listens_for(Session, "after_commit")
def _run_after_commit_callbacks(session: Session) -> None:
    # SQLAlchemy also fires after_commit when a SAVEPOINT is released; only the real commit
    # makes rows visible to workers.
    if session.in_nested_transaction():
        return
    for callback in session.info.pop("after_commit", []):
        try:
            callback()
        except Exception:
            # The data is already committed; a failed enqueue must not turn into a 500.
            logger.exception("after-commit callback failed")


@event.listens_for(Session, "after_soft_rollback")
def _drop_after_commit_callbacks(session: Session, previous_transaction: Any) -> None:
    # Only a rollback of the whole transaction cancels queued work. A savepoint rollback keeps
    # it, so tasks must tolerate rows that turn out not to exist.
    if previous_transaction.parent is None:
        session.info.pop("after_commit", None)


@contextmanager
def get_session(agency_id: uuid.UUID) -> Iterator[Session]:
    """Context manager for a session bound to an agency."""
    from app.core.tenancy import tenant_session

    db = tenant_session(agency_id)
    try:
        yield db
    finally:
        db.close()
