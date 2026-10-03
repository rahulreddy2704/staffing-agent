"""matches: an "applied" status, set when the consultant's submission goes out (BS3/BS5)

Revision ID: 0012
Revises: 0011
Create Date: 2026-10-03
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = "'new', 'shortlisted', 'rejected', 'contacted'"
NEW_STATUSES = "'new', 'shortlisted', 'rejected', 'contacted', 'applied'"


def _status_check(values: str) -> None:
    op.drop_constraint("ck_matches_match_status", "matches", type_="check")
    op.create_check_constraint("ck_matches_match_status", "matches", f"status IN ({values})")


def upgrade() -> None:
    _status_check(NEW_STATUSES)


def downgrade() -> None:
    # The submission still records that it went out; the match goes back to the shortlist.
    op.execute("UPDATE matches SET status = 'shortlisted' WHERE status = 'applied'")
    _status_check(OLD_STATUSES)
