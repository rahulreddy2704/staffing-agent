"""follow-up nudges: rules, steps, follow-ups, placements (C9)

Revision ID: 0020
Revises: 0017
Create Date: 2026-10-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings
from migrations.rls import (
    create_lookup_function,
    disable_tenant_rls,
    drop_lookup_function,
    enable_tenant_rls,
)

revision: str = "0020"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("nudge_rules", "nudge_steps", "follow_ups", "placements")
AGENCIES_LOOKUP = ("lookup_nudge_agencies", [])
TRIGGERS = (
    "'outreach_no_reply', 'prescreen_pending', 'start_confirm', 'start_checkin',"
    " 'client_followup', 'ghosting_risk'"
)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def _tenant(table: str) -> list:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["agency_id"],
            ["agencies.id"],
            name=f"fk_{table}_agency_id_agencies",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    # Postgres FK checks ignore RLS; the composite key keeps references inside one agency.
    return sa.ForeignKeyConstraint(
        ["agency_id", column],
        [f"{target}.agency_id", f"{target}.id"],
        name=f"fk_{table}_{column}_same_agency",
    )


def _unique_id(table: str) -> sa.UniqueConstraint:
    return sa.UniqueConstraint("agency_id", "id", name=f"uq_{table}_agency_id_id")


def upgrade() -> None:
    t = "nudge_rules"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("delay_hours", sa.Integer(), nullable=False),
        sa.Column("max_repeats", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("repeat_hours", sa.Integer(), server_default=sa.text("24"), nullable=False),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column(
            "active_since",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(f"trigger IN ({TRIGGERS})", name=f"ck_{t}_nudge_trigger"),
        sa.CheckConstraint("channel IN ('auto', 'sms', 'email')", name=f"ck_{t}_nudge_channel"),
        sa.CheckConstraint("delay_hours BETWEEN 0 AND 720", name=f"ck_{t}_delay_range"),
        sa.CheckConstraint("max_repeats BETWEEN 1 AND 5", name=f"ck_{t}_repeats_range"),
        sa.CheckConstraint("repeat_hours BETWEEN 1 AND 720", name=f"ck_{t}_repeat_gap_range"),
        _unique_id(t),
        sa.UniqueConstraint("agency_id", "trigger", name=f"uq_{t}_trigger"),
        _fk(t, "updated_by_user_id", "users"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])

    t = "nudge_steps"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("reason", sa.String(length=60), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('fired', 'skipped', 'cancelled')", name=f"ck_{t}_nudge_step_status"
        ),
        sa.CheckConstraint("step >= 1", name=f"ck_{t}_step_positive"),
        _unique_id(t),
        sa.UniqueConstraint("agency_id", "rule_id", "subject_id", "step", name=f"uq_{t}_key"),
        _fk(t, "rule_id", "nudge_rules"),
        _fk(t, "candidate_id", "candidates"),
        _fk(t, "job_id", "job_orders"),
        _fk(t, "message_id", "outreach_messages"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_candidate", t, ["agency_id", "candidate_id"])
    op.create_index(f"ix_{t}_agency_fired", t, ["agency_id", "fired_at"])
    op.create_index(f"ix_{t}_message", t, ["agency_id", "message_id"])
    op.create_index(f"ix_{t}_subject", t, ["agency_id", "subject_id"])
    op.create_index(f"ix_{t}_job", t, ["agency_id", "job_id"])

    t = "follow_ups"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=10), server_default=sa.text("'open'"), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("submission_id", sa.Uuid(), nullable=True),
        sa.Column("assigned_user_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("resolution", sa.String(length=30), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "kind IN ('client_followup', 'ghosting_risk')", name=f"ck_{t}_follow_up_kind"
        ),
        sa.CheckConstraint(
            "status IN ('open', 'done', 'dismissed')", name=f"ck_{t}_follow_up_status"
        ),
        sa.CheckConstraint(
            "(status = 'open') = (resolved_at IS NULL)", name=f"ck_{t}_resolved_has_time"
        ),
        _unique_id(t),
        sa.UniqueConstraint("agency_id", "step_id", name=f"uq_{t}_step"),
        _fk(t, "step_id", "nudge_steps"),
        _fk(t, "candidate_id", "candidates"),
        _fk(t, "job_id", "job_orders"),
        _fk(t, "submission_id", "submissions"),
        _fk(t, "assigned_user_id", "users"),
        _fk(t, "resolved_by_user_id", "users"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_status", t, ["agency_id", "status", "due_at"])
    op.create_index(f"ix_{t}_agency_candidate", t, ["agency_id", "candidate_id"])
    op.create_index(f"ix_{t}_agency_job", t, ["agency_id", "job_id"])

    t = "placements"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("bill_rate", sa.Numeric(10, 2), nullable=True),
        sa.Column("pay_rate", sa.Numeric(10, 2), nullable=True),
        sa.Column("rate_unit", sa.String(length=10), nullable=True),
        sa.Column(
            "status", sa.String(length=10), server_default=sa.text("'scheduled'"), nullable=False
        ),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('scheduled', 'active', 'ended', 'cancelled')",
            name=f"ck_{t}_placement_status",
        ),
        sa.CheckConstraint(
            "rate_unit IS NULL OR rate_unit IN ('hour', 'year')",
            name=f"ck_{t}_placement_rate_unit",
        ),
        sa.CheckConstraint(
            "end_date IS NULL OR end_date >= start_date", name=f"ck_{t}_end_after_start"
        ),
        sa.CheckConstraint(
            "coalesce(bill_rate, 0) >= 0 AND coalesce(pay_rate, 0) >= 0",
            name=f"ck_{t}_rates_not_negative",
        ),
        sa.CheckConstraint(
            "(bill_rate IS NULL AND pay_rate IS NULL) = (rate_unit IS NULL)",
            name=f"ck_{t}_rates_have_unit",
        ),
        _unique_id(t),
        sa.UniqueConstraint("agency_id", "submission_id", name=f"uq_{t}_submission"),
        _fk(t, "submission_id", "submissions"),
        _fk(t, "created_by_user_id", "users"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_start", t, ["agency_id", "status", "start_date"])

    for table in TABLES:
        enable_tenant_rls(table)

    # The agencies the 5-minute beat visits: every one with Recruitment on.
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
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    for table in reversed(TABLES):
        op.drop_table(table)
