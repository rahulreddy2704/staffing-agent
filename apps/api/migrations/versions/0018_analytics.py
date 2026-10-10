"""analytics (C7): the recruiting agencies lookup for the weekly email

Revision ID: 0018
Revises: 0017
Create Date: 2026-10-10

No new tables: every number is computed from the activity log and the core tables. The weekly
email goes to every agency that has Recruitment on, which only a SECURITY DEFINER function can
list across agencies (the bench email's 0013 function is keyed on Bench Sales instead).
"""

from collections.abc import Sequence

from app.core.config import get_settings
from migrations.rls import create_lookup_function, drop_lookup_function

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AGENCIES_LOOKUP = ("lookup_recruitment_agencies", [])


def upgrade() -> None:
    # A missing setting means on (agencies made before the switch), as agencies.recruitment_enabled.
    create_lookup_function(
        *AGENCIES_LOOKUP,
        returns="agency_ids uuid[]",
        body=(
            "SELECT coalesce(array_agg(a.id ORDER BY a.id), '{}') FROM agencies a"
            " WHERE coalesce((a.settings ->> 'recruitment_enabled')::boolean, true)"
        ),
        app_role=get_settings().db_app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*AGENCIES_LOOKUP)
