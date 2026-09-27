"""Row-level security helpers for migrations.

Every tenant table gets enable_tenant_rls() in the migration that creates it; a test fails if
one is missing. A row is visible only when its tenant column matches `app.agency_id`, which
app/core/tenancy.py sets at the start of every transaction. There is no bypass switch: the
app role can't turn the policy off. The table owner is exempt (RLS is enabled, not forced),
which is how migrations and the SECURITY DEFINER lookup functions read across agencies, so
the app role must never own a table (checked on every new connection).

Old migrations import these helpers, so never change the SQL they emit; add a new helper.
"""

from alembic import op

_CURRENT_AGENCY = "NULLIF(current_setting('app.agency_id', true), '')::uuid"


def enable_tenant_rls(table: str, column: str = "agency_id") -> None:
    predicate = f"({column} = {_CURRENT_AGENCY})"
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation ON {table} USING {predicate} WITH CHECK {predicate}"
    )


def disable_tenant_rls(table: str) -> None:
    op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")


def create_lookup_function(
    name: str, params: list[tuple[str, str]], returns: str, body: str, app_role: str
) -> None:
    """A SECURITY DEFINER function the app role may call to read across agencies.

    Keep each one to a single indexed lookup returning only what's needed to find the tenant.
    `params` is [(name, type)], e.g. [("p_email", "text")].
    """
    declared = ", ".join(f"{param} {type_}" for param, type_ in params)
    types = ", ".join(type_ for _, type_ in params)
    op.execute(
        f"CREATE FUNCTION {name}({declared}) RETURNS TABLE ({returns})"
        " LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp"
        f" AS $$ {body} $$"
    )
    op.execute(f"REVOKE ALL ON FUNCTION {name}({types}) FROM PUBLIC")
    op.execute(f'GRANT EXECUTE ON FUNCTION {name}({types}) TO "{app_role}"')


def drop_lookup_function(name: str, params: list[tuple[str, str]]) -> None:
    types = ", ".join(type_ for _, type_ in params)
    op.execute(f"DROP FUNCTION IF EXISTS {name}({types})")
