"""Tenant isolation, database layer: row-level security, privileges and foreign keys."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.db import Base, database_role_problems, get_engine
from app.core.tenancy import TenantRoot, TenantScoped, cross_tenant_lookup, tenant_session
from tests.support import new_invite


def _uuid(value: str) -> uuid.UUID:
    return uuid.UUID(value)


def test_rls_hides_other_agencies_from_raw_sql(agencies):
    a, b = agencies
    with tenant_session(_uuid(a.agency_id)) as db:
        agency_ids = db.execute(text("SELECT agency_id FROM users")).scalars().all()
        assert {str(i) for i in agency_ids} == {a.agency_id}
        for table in ("users", "invites", "activities"):
            count = db.execute(
                text(f"SELECT count(*) FROM {table} WHERE agency_id = :b"), {"b": b.agency_id}
            ).scalar()
            assert count == 0, table
        assert db.execute(text("SELECT count(*) FROM agencies")).scalar() == 1


def test_there_is_no_switch_that_turns_rls_off(agencies):
    a, _ = agencies
    with tenant_session(_uuid(a.agency_id)) as db:
        # The review found the old policy honoured app.bypass_rls; nothing may do that now.
        db.execute(text("SELECT set_config('app.bypass_rls', 'on', true)"))
        assert db.execute(text("SELECT count(DISTINCT agency_id) FROM users")).scalar() == 1
    with get_engine().connect() as conn:
        conn.execute(text("SELECT set_config('app.bypass_rls', 'on', true)"))
        assert conn.execute(text("SELECT count(*) FROM users")).scalar() == 0


def test_rls_blocks_raw_writes_into_another_agency(agencies):
    a, b = agencies
    with (
        tenant_session(_uuid(a.agency_id)) as db,
        pytest.raises(DBAPIError, match="row-level security"),
    ):
        db.execute(
            text(
                "INSERT INTO invites (id, agency_id, email, role, token_nonce, token_hash,"
                " expires_at) VALUES (gen_random_uuid(), :b, 'x@example.com', 'recruiter',"
                " 'n', :h, now() + interval '1 day')"
            ),
            {"b": b.agency_id, "h": "f" * 64},
        )
    with tenant_session(_uuid(a.agency_id)) as db:
        result = db.execute(
            text("UPDATE users SET name = 'hijacked' WHERE agency_id = :b"), {"b": b.agency_id}
        )
        assert result.rowcount == 0
        db.rollback()


def test_no_tenant_means_no_rows_and_context_does_not_leak(agencies):
    a, _ = agencies
    with tenant_session(_uuid(a.agency_id)) as db:
        assert db.execute(text("SELECT count(*) FROM users")).scalar() == 2
        db.commit()
    # A pooled connection must not carry the previous transaction's tenant.
    with get_engine().connect() as conn:
        setting = conn.execute(text("SELECT current_setting('app.agency_id', true)")).scalar()
        assert setting in (None, "")
        assert conn.execute(text("SELECT count(*) FROM users")).scalar() == 0


def test_references_cannot_point_into_another_agency(agencies):
    """FK checks ignore RLS; the composite (agency_id, id) keys close that gap."""
    a, b = agencies
    for target in (b.user_id, str(uuid.uuid4())):  # another agency's user, or nobody at all
        with tenant_session(_uuid(a.agency_id)) as db:
            db.add(new_invite(invited_by_user_id=_uuid(target)))
            with pytest.raises(IntegrityError, match="same_agency"):
                db.flush()


def test_lookup_functions_find_the_tenant_and_nothing_else(agencies):
    a, b = agencies
    row = cross_tenant_lookup("lookup_login", b.email)  # works whichever agency it's in
    assert row._fields == ("user_id", "agency_id", "password_hash", "is_active")
    assert (str(row.user_id), str(row.agency_id), row.is_active) == (b.user_id, b.agency_id, True)
    assert cross_tenant_lookup("lookup_login", "nobody@example.com") is None
    with pytest.raises(ValueError):
        cross_tenant_lookup("users; DROP TABLE users; --")


def test_every_table_is_tenant_scoped_and_protected_by_rls(admin_engine: Engine):
    for mapper in Base.registry.mappers:
        assert issubclass(mapper.class_, TenantScoped | TenantRoot), mapper.class_.__name__
    with admin_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.relname, c.relrowsecurity,"
                " EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid"
                "   AND p.polname = 'tenant_isolation') AS has_policy"
                " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname = 'public' AND c.relkind = 'r'"
                "   AND c.relname <> 'alembic_version'"
            )
        ).all()
    tables = {row.relname: row for row in rows}
    assert set(tables) == {table.name for table in Base.metadata.sorted_tables}
    for name, row in tables.items():
        assert row.relrowsecurity and row.has_policy, name


def test_the_app_role_cannot_escape_rls(admin_engine: Engine):
    app_connection = get_engine().raw_connection()
    try:
        assert database_role_problems(app_connection) == []
    finally:
        app_connection.close()
    owner_connection = admin_engine.raw_connection()
    try:
        assert "owns tables" in database_role_problems(owner_connection)
    finally:
        owner_connection.close()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE activities SET action = 'tampered.value'",
        "DELETE FROM activities",
        "DELETE FROM users",
        "DELETE FROM agencies",
    ],
)
def test_the_app_role_cannot_rewrite_history(agencies, statement):
    a, _ = agencies
    with (
        tenant_session(_uuid(a.agency_id)) as db,
        pytest.raises(DBAPIError, match="permission denied"),
    ):
        db.execute(text(statement))
