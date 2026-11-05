"""bench gate (BS8): gate decisions, daily source counts, the posting fingerprint, cleared text

Revision ID: 0034
Revises: 0033
Create Date: 2026-11-05

Additive only: no existing row is changed or deleted. Adds
- gate_decisions: one row per posting the gate did not let through (fingerprint, reason, status,
  mode, times; never the posting text), RLS on;
- source_daily_stats: per agency, source and day, what the gate evaluated and passed and why it
  blocked the rest, RLS on;
- job_orders.gate_fingerprint: the posting's duplicate key, so duplicates are found without
  re-reading text. Null for requirements made before the gate;
- raw_postings.text_cleared_at: set when the gate cleared a posting's text.

Rollback: drops the two tables and the two columns. Requirements and postings keep everything
they had; the gate's history and duplicate keys are what is lost.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.rls import disable_tenant_rls, enable_tenant_rls

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _same_agency_fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["agency_id", column],
        [f"{target}.agency_id", f"{target}.id"],
        name=f"fk_{table}_{column}_same_agency",
    )


def upgrade() -> None:
    op.add_column("job_orders", sa.Column("gate_fingerprint", sa.String(length=64), nullable=True))
    op.create_index(
        "ix_job_orders_agency_gate_fingerprint", "job_orders", ["agency_id", "gate_fingerprint"]
    )
    op.add_column(
        "raw_postings",
        sa.Column("text_cleared_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "gate_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("raw_posting_id", sa.Uuid(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('observed', 'rejected', 'held')", name="ck_gate_decisions_status_values"
        ),
        sa.CheckConstraint("mode IN ('observe', 'enforce')", name="ck_gate_decisions_mode_values"),
        sa.ForeignKeyConstraint(
            ["agency_id"],
            ["agencies.id"],
            name="fk_gate_decisions_agency_id_agencies",
            ondelete="CASCADE",
        ),
        _same_agency_fk("gate_decisions", "source_id", "sources"),
        _same_agency_fk("gate_decisions", "raw_posting_id", "raw_postings"),
        sa.PrimaryKeyConstraint("id", name="pk_gate_decisions"),
        sa.UniqueConstraint("agency_id", "raw_posting_id", name="uq_gate_decisions_raw_posting"),
    )
    op.create_index("ix_gate_decisions_agency_id", "gate_decisions", ["agency_id"])
    op.create_index(
        "ix_gate_decisions_agency_expires", "gate_decisions", ["agency_id", "expires_at"]
    )
    enable_tenant_rls("gate_decisions")

    op.create_table(
        "source_daily_stats",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("evaluated", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("passed", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "rejected",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("est_cost_micros", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("soft_warned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hard_stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "evaluated >= 0 AND passed >= 0 AND est_cost_micros >= 0",
            name="ck_source_daily_stats_counts_not_negative",
        ),
        sa.ForeignKeyConstraint(
            ["agency_id"],
            ["agencies.id"],
            name="fk_source_daily_stats_agency_id_agencies",
            ondelete="CASCADE",
        ),
        _same_agency_fk("source_daily_stats", "source_id", "sources"),
        sa.PrimaryKeyConstraint("id", name="pk_source_daily_stats"),
        sa.UniqueConstraint("agency_id", "source_id", "day", name="uq_source_daily_stats_day"),
    )
    op.create_index("ix_source_daily_stats_agency_id", "source_daily_stats", ["agency_id"])
    enable_tenant_rls("source_daily_stats")


def downgrade() -> None:
    disable_tenant_rls("source_daily_stats")
    op.drop_index("ix_source_daily_stats_agency_id", table_name="source_daily_stats")
    op.drop_table("source_daily_stats")
    disable_tenant_rls("gate_decisions")
    op.drop_index("ix_gate_decisions_agency_expires", table_name="gate_decisions")
    op.drop_index("ix_gate_decisions_agency_id", table_name="gate_decisions")
    op.drop_table("gate_decisions")
    op.drop_column("raw_postings", "text_cleared_at")
    op.drop_index("ix_job_orders_agency_gate_fingerprint", table_name="job_orders")
    op.drop_column("job_orders", "gate_fingerprint")
