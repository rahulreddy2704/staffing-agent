"""retention (C13): the all-agencies lookup for the daily retention sweep

Revision ID: 0025
Revises: 0024
Create Date: 2026-10-12

No new tables. The sweep has to visit every agency, and only a SECURITY DEFINER function can list
agencies across tenants. Rollback: drop the function; nothing else depends on it. The settings
live in agencies.settings["retention"], so no data needs converting either way.
"""

from collections.abc import Sequence

from app.core.config import get_settings
from migrations.rls import create_lookup_function, drop_lookup_function

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALL_AGENCIES_LOOKUP = ("lookup_all_agencies", [])


def upgrade() -> None:
    create_lookup_function(
        *ALL_AGENCIES_LOOKUP,
        returns="agency_ids uuid[]",
        body="SELECT coalesce(array_agg(a.id ORDER BY a.id), '{}') FROM agencies a",
        app_role=get_settings().db_app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*ALL_AGENCIES_LOOKUP)
