"""retention (C13): strip candidate metadata from the activity log, without widening it

Revision ID: 0026
Revises: 0025
Create Date: 2026-10-12

The activity log is append-only for the app role (foundation: REVOKE UPDATE, DELETE). Retention
must still strip personal details from a candidate's past rows and keep the rows themselves as
the audit trail. This one SECURITY DEFINER function does exactly that, for one agency and one
candidate, and leaves the anonymised row alone. The app role may call it and nothing else.

Rollback: drop the function. The stripped metadata cannot be restored, which is the point; a
downgrade only removes the ability to strip it again.
"""

from collections.abc import Sequence

from alembic import op

from app.core.config import get_settings

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = "strip_candidate_activity_meta(uuid, uuid)"


def upgrade() -> None:
    app_role = get_settings().db_app_role
    op.execute(
        "CREATE FUNCTION strip_candidate_activity_meta(p_agency uuid, p_candidate uuid)"
        " RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp"
        " AS $$ DECLARE n integer; BEGIN"
        " UPDATE activities SET metadata = '{}'::jsonb"
        " WHERE agency_id = p_agency AND entity_type = 'candidate' AND entity_id = p_candidate"
        " AND action <> 'candidate.anonymised';"
        " GET DIAGNOSTICS n = ROW_COUNT; RETURN n; END $$"
    )
    op.execute(f"REVOKE ALL ON FUNCTION {FUNCTION} FROM PUBLIC")
    op.execute(f'GRANT EXECUTE ON FUNCTION {FUNCTION} TO "{app_role}"')


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {FUNCTION}")
