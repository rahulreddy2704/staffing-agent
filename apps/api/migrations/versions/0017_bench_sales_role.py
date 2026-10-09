"""bench_sales role, and no outreach dispatch for agencies with Recruitment turned off

Revision ID: 0017
Revises: 0016
Create Date: 2026-10-09
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_ROLES = "'owner', 'admin', 'recruiter'"
NEW_ROLES = OLD_ROLES + ", 'bench_sales'"
CHECKS = (("users", "ck_users_user_role"), ("invites", "ck_invites_invite_role"))

# The 0014 body, plus the agencies join. Without it, one agency's held messages would fill the
# batch every minute and starve everyone else's.
DUE_SIGNATURE = "lookup_outreach_due(p_now timestamptz, p_limit integer)"
DUE_WHERE = (
    "(m.status = 'scheduled' AND m.send_after <= p_now)"
    " OR (m.status = 'queued' AND m.updated_at < p_now - interval '10 minutes')"
    " OR (m.status = 'sending' AND m.updated_at < p_now - interval '15 minutes')"
    " OR (m.status = 'received' AND m.label IS NULL"
    " AND m.updated_at < p_now - interval '5 minutes')"
)
OLD_DUE = f"SELECT m.agency_id, m.id FROM outreach_messages m WHERE {DUE_WHERE} " + (
    "ORDER BY m.send_after NULLS FIRST LIMIT p_limit"
)
NEW_DUE = (
    "SELECT m.agency_id, m.id FROM outreach_messages m JOIN agencies a ON a.id = m.agency_id"
    " WHERE COALESCE(a.settings ->> 'recruitment_enabled', 'true') <> 'false'"
    f" AND ({DUE_WHERE}) ORDER BY m.send_after NULLS FIRST LIMIT p_limit"
)


def _roles(roles: str) -> None:
    for table, name in CHECKS:
        # op.f keeps the naming convention from prefixing a name that already has its prefix.
        op.drop_constraint(op.f(name), table, type_="check")
        op.create_check_constraint(op.f(name), table, f"role IN ({roles})")


def _due_lookup(body: str) -> None:
    # REPLACE keeps the function's owner and the app role's EXECUTE grant.
    op.execute(
        f"CREATE OR REPLACE FUNCTION {DUE_SIGNATURE}"
        " RETURNS TABLE (agency_id uuid, message_id uuid)"
        " LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp"
        f" AS $$ {body} $$"
    )


def upgrade() -> None:
    _roles(NEW_ROLES)
    _due_lookup(NEW_DUE)


def downgrade() -> None:
    # A bench sales user becomes a recruiter, the nearest role that still exists.
    for table, _ in CHECKS:
        op.execute(f"UPDATE {table} SET role = 'recruiter' WHERE role = 'bench_sales'")
    _roles(OLD_ROLES)
    _due_lookup(OLD_DUE)
