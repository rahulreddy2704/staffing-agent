"""requirement sources: link requirements to the BS1 source and raw posting they came from

Revision ID: 0008
Revises: 0007
Create Date: 2026-09-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_SOURCES = "'manual', 'paste', 'email'"
NEW_SOURCES = "'manual', 'paste', 'email', 'inbox', 'board'"


def _source_check(values: str) -> None:
    op.drop_constraint("ck_job_orders_job_source", "job_orders", type_="check")
    op.create_check_constraint("ck_job_orders_job_source", "job_orders", f"source IN ({values})")


def upgrade() -> None:
    _source_check(NEW_SOURCES)
    op.add_column("job_orders", sa.Column("source_id", sa.Uuid(), nullable=True))
    op.add_column("job_orders", sa.Column("raw_posting_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_job_orders_source_id_same_agency",
        "job_orders",
        "sources",
        ["agency_id", "source_id"],
        ["agency_id", "id"],
    )
    op.create_foreign_key(
        "fk_job_orders_raw_posting_id_same_agency",
        "job_orders",
        "raw_postings",
        ["agency_id", "raw_posting_id"],
        ["agency_id", "id"],
    )
    op.create_unique_constraint(
        "uq_job_orders_raw_posting", "job_orders", ["agency_id", "raw_posting_id"]
    )
    op.create_index("ix_job_orders_agency_source", "job_orders", ["agency_id", "source_id"])


def downgrade() -> None:
    op.drop_index("ix_job_orders_agency_source", table_name="job_orders")
    op.drop_constraint("uq_job_orders_raw_posting", "job_orders", type_="unique")
    op.drop_constraint("fk_job_orders_raw_posting_id_same_agency", "job_orders", type_="foreignkey")
    op.drop_constraint("fk_job_orders_source_id_same_agency", "job_orders", type_="foreignkey")
    op.drop_column("job_orders", "raw_posting_id")
    op.drop_column("job_orders", "source_id")
    # Requirements from sources would violate the old CHECK; they're vendor postings, not
    # client job orders, so they go (the raw postings stay and can be turned into them again).
    op.execute("DELETE FROM job_orders WHERE source IN ('inbox', 'board')")
    _source_check(OLD_SOURCES)
