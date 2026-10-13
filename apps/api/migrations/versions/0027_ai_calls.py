"""ai audit (C13): one hash-only row per model call, per agency

Revision ID: 0027
Revises: 0026
Create Date: 2026-10-12

Rollback: drop the table. Nothing reads it from the rest of the schema, so a downgrade loses only
the audit trail, which is why this is the table to drop first if a rollback is ever needed.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.rls import disable_tenant_rls, enable_tenant_rls

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_calls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("prompt", sa.String(length=120), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("input_sha256", sa.String(length=64), nullable=False),
        sa.Column("output_sha256", sa.String(length=64), nullable=True),
        sa.Column("request_id", sa.String(length=120), nullable=True),
        sa.Column("input_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("latency_ms", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.ForeignKeyConstraint(["agency_id"], ["agencies.id"], name="fk_ai_calls_agency_id_agencies", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_ai_calls"),
    )
    op.create_index("ix_ai_calls_agency_id", "ai_calls", ["agency_id"])
    op.create_index("ix_ai_calls_agency_created", "ai_calls", ["agency_id", "created_at"])
    enable_tenant_rls("ai_calls")


def downgrade() -> None:
    disable_tenant_rls("ai_calls")
    op.drop_table("ai_calls")
