"""Tenant isolation, ORM layer: every statement is scoped even before Postgres checks it."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import delete, event, func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.core.tenancy import TenantIsolationError, tenant_session
from app.modules.auth.models import Agency, Invite, User
from tests.support import new_invite


def _uuid(value: str) -> uuid.UUID:
    return uuid.UUID(value)


@contextmanager
def captured_sql() -> Iterator[list[str]]:
    """The SELECT/UPDATE/DELETE statements sent while the block runs."""
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        is_query = statement.lstrip().upper().startswith(("SELECT", "UPDATE", "DELETE"))
        if is_query and "set_config" not in statement:
            statements.append(statement)

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", capture)


def _filters_agency(statement: str) -> bool:
    return "AGENCY_ID =" in statement.upper().split("WHERE", 1)[-1]


def test_reads_only_see_the_session_agency(agencies):
    a, b = agencies
    with tenant_session(_uuid(a.agency_id)) as db:
        users = db.scalars(select(User)).all()
        assert len(users) == 2
        assert {str(u.agency_id) for u in users} == {a.agency_id}
        assert db.get(User, _uuid(b.user_id)) is None
        assert [str(agency.id) for agency in db.scalars(select(Agency))] == [a.agency_id]
        assert db.scalar(select(func.count()).select_from(User)) == 2
        assert {str(i.agency_id) for i in db.scalars(select(Invite))} == {a.agency_id}
        joined = db.execute(
            select(Invite.email, User.name).join(User, User.id == Invite.invited_by_user_id)
        ).all()
        assert len(joined) == 1


def test_selects_updates_deletes_and_lazy_loads_all_carry_the_agency_filter(agencies):
    a, _ = agencies
    with tenant_session(_uuid(a.agency_id)) as db, captured_sql() as statements:
        invite = db.scalars(select(Invite)).one()
        db.expire(invite, ["invited_by"])
        assert invite.invited_by is not None  # lazy load
        db.execute(update(User).where(User.name == "nobody").values(name="x"))
        db.execute(delete(Invite).where(Invite.email == "nobody@example.com"))
        db.rollback()
    assert len(statements) == 4
    for statement in statements:
        assert _filters_agency(statement), statement


@pytest.mark.allow_silent_writes
def test_bulk_update_and_delete_leave_other_agencies_alone(agencies, admin_engine: Engine):
    a, b = agencies
    with tenant_session(_uuid(a.agency_id)) as db:
        db.execute(update(User).values(name="Renamed"))
        db.execute(delete(Invite))
        db.commit()
    with admin_engine.connect() as conn:
        name = conn.execute(text("SELECT name FROM users WHERE id = :id"), {"id": b.user_id})
        assert name.scalar() == "Olivia Owner"
        count = conn.execute(
            text("SELECT count(*) FROM invites WHERE agency_id = :b"), {"b": b.agency_id}
        )
        assert count.scalar() == 1


def test_bulk_update_by_primary_key_is_refused(agencies):
    a, b = agencies
    with (
        tenant_session(_uuid(a.agency_id)) as db,
        captured_sql() as statements,
        pytest.raises(TenantIsolationError, match="primary key"),
    ):
        db.execute(update(User), [{"id": _uuid(b.user_id), "name": "Hijacked"}])
    assert statements == []  # refused before anything reached the database


def test_orm_insert_statements_and_agency_changes_are_refused(agencies):
    a, b = agencies
    with tenant_session(_uuid(a.agency_id)) as db:
        with pytest.raises(TenantIsolationError, match="session.add"):
            db.execute(insert(Invite).values(agency_id=_uuid(b.agency_id)))
        with pytest.raises(TenantIsolationError, match="agency_id"):
            db.execute(
                update(User).where(User.id == _uuid(a.user_id)).values(agency_id=_uuid(b.agency_id))
            )
        with pytest.raises(TenantIsolationError, match="agency_id"):
            db.execute(update(User), [{"id": _uuid(a.user_id), "agency_id": _uuid(b.agency_id)}])


def test_query_without_a_tenant_raises():
    with Session(bind=get_engine()) as db, pytest.raises(TenantIsolationError):
        db.scalars(select(User)).all()


def test_new_rows_are_stamped_with_the_session_agency(agencies):
    a, _ = agencies
    with tenant_session(_uuid(a.agency_id)) as db:
        invite = new_invite()
        db.add(invite)
        db.flush()
        assert str(invite.agency_id) == a.agency_id
        db.rollback()


def test_rows_and_objects_of_another_agency_are_refused(agencies):
    a, b = agencies
    with tenant_session(_uuid(a.agency_id)) as db, pytest.raises(TenantIsolationError):
        db.add(new_invite(agency_id=_uuid(b.agency_id)))
    with tenant_session(_uuid(a.agency_id)) as db, pytest.raises(TenantIsolationError):
        db.add(Agency(id=uuid.uuid4(), name="Not mine"))
    with tenant_session(_uuid(a.agency_id)) as db:
        user = db.get(User, _uuid(a.user_id))
        user.agency_id = _uuid(b.agency_id)
        with pytest.raises(TenantIsolationError):
            db.flush()
    # An object loaded for agency B can't be attached to agency A's session.
    with tenant_session(_uuid(b.agency_id)) as db_b:
        b_user = db_b.get(User, _uuid(b.user_id))
        db_b.expunge(b_user)
    with tenant_session(_uuid(a.agency_id)) as db, pytest.raises(TenantIsolationError):
        db.add(b_user)
