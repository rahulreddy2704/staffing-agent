"""raw postings: remember when turning one into a requirement failed, so ingest skips it

Revision ID: 0031
Revises: 0030
Create Date: 2026-10-26

Rollback: drops the column. Postings that failed then become pending again.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "raw_postings",
        sa.Column("ingest_failed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("raw_postings", "ingest_failed_at")
