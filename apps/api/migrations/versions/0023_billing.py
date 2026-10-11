"""billing: subscription state, usage counters, and webhook events (C12)

Revision ID: 0023
Revises: 0017
Create Date: 2026-10-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.rls import enable_tenant_rls

revision: str = "0023"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "billing_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("stripe_customer_id", sa.String(length=100), nullable=True),
        sa.Column("stripe_subscription_id", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=True),
        sa.Column("plan", sa.String(length=30), nullable=True),
        sa.Column("seats", sa.Integer(), nullable=True),
        sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_at_period_end", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last_event_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("seats IS NULL OR seats >= 1", name="ck_billing_accounts_seats_positive"),
        sa.ForeignKeyConstraint(["agency_id"], ["agencies.id"], name="fk_billing_accounts_agency_id_agencies", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_billing_accounts"),
        sa.UniqueConstraint("agency_id", name="uq_billing_accounts_agency"),
        sa.UniqueConstraint("stripe_customer_id", name="uq_billing_accounts_customer"),
        sa.UniqueConstraint("stripe_subscription_id", name="uq_billing_accounts_subscription"),
    )
    op.create_index("ix_billing_accounts_agency_id", "billing_accounts", ["agency_id"])
    enable_tenant_rls("billing_accounts")

    op.create_table(
        "usage_counters",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("metric", sa.String(length=20), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("used", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("soft_warned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("metric IN ('sms_segments', 'ai_calls')", name="ck_usage_counters_metric_values"),
        sa.CheckConstraint("used >= 0", name="ck_usage_counters_used_not_negative"),
        sa.ForeignKeyConstraint(["agency_id"], ["agencies.id"], name="fk_usage_counters_agency_id_agencies", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_usage_counters"),
        sa.UniqueConstraint("agency_id", "metric", "period_start", name="uq_usage_counters_period"),
    )
    op.create_index("ix_usage_counters_agency_id", "usage_counters", ["agency_id"])
    enable_tenant_rls("usage_counters")

    op.create_table(
        "billing_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("stripe_event_id", sa.String(length=100), nullable=False),
        sa.Column("type", sa.String(length=100), nullable=False),
        sa.Column("applied", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["agency_id"], ["agencies.id"], name="fk_billing_events_agency_id_agencies", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_billing_events"),
        sa.UniqueConstraint("stripe_event_id", name="uq_billing_events_event"),
    )
    op.create_index("ix_billing_events_agency_id", "billing_events", ["agency_id"])
    enable_tenant_rls("billing_events")


def downgrade() -> None:
    op.drop_table("billing_events")
    op.drop_table("usage_counters")
    op.drop_table("billing_accounts")
