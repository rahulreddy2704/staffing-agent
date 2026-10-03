"""tracker: submission milestones and follow-ups, and the bench-sales agencies lookup (BS6)

Revision ID: 0013
Revises: 0012
Create Date: 2026-10-03

The milestones record when a submission first reached a stage, so the funnel and the vendor
stats don't depend on where it is now (an interview that ended in a rejection still counts as
an interview). Existing rows are filled from their current status.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings
from migrations.rls import create_lookup_function, drop_lookup_function

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MILESTONES = ("vendor_responded_at", "interviewed_at", "placed_at", "followed_up_at")
AGENCIES_LOOKUP = ("lookup_bench_sales_agencies", [])


def upgrade() -> None:
    for name in MILESTONES:
        op.add_column("submissions", sa.Column(name, sa.DateTime(timezone=True), nullable=True))
    op.execute(
        "UPDATE submissions SET vendor_responded_at = status_changed_at"
        " WHERE status IN ('vendor_ack', 'interview', 'rejected', 'placed')"
    )
    op.execute(
        "UPDATE submissions SET interviewed_at = status_changed_at"
        " WHERE status IN ('interview', 'placed')"
    )
    op.execute("UPDATE submissions SET placed_at = status_changed_at WHERE status = 'placed'")
    # The weekly bench email goes to every agency that hasn't switched Bench Sales off.
    create_lookup_function(
        *AGENCIES_LOOKUP,
        returns="agency_ids uuid[]",
        body=(
            "SELECT coalesce(array_agg(a.id ORDER BY a.id), '{}') FROM agencies a"
            " WHERE coalesce((a.settings ->> 'bench_sales_enabled')::boolean, true)"
        ),
        app_role=get_settings().db_app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*AGENCIES_LOOKUP)
    for name in reversed(MILESTONES):
        op.drop_column("submissions", name)
