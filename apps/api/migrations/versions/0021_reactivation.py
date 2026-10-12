"""reactivation: campaigns, recipients (availability links) and the data answers changed

Revision ID: 0021
Revises: 0017
Create Date: 2026-10-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings
from migrations.rls import (
    create_lookup_function,
    disable_tenant_rls,
    drop_lookup_function,
    enable_tenant_rls,
)

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("reactivation_campaigns", "reactivation_recipients", "reactivation_changes")
LINK_LOOKUP = ("lookup_reactivation_link", [("p_token", "text")])
NEW_TOKEN = "replace(gen_random_uuid()::text, '-', '')"
OLD_TRIGGERS = "'activation', 'reactivation', 'manual'"
NEW_TRIGGERS = OLD_TRIGGERS + ", 'candidate_open'"
# The name the naming convention gave the 0004 constraint in the database.
TRIGGER_CHECK = "ck_match_runs_ck_match_runs_match_run_trigger"


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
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


def _jsonb(name: str, empty: str) -> sa.Column:
    return sa.Column(
        name, postgresql.JSONB(), server_default=sa.text(f"'{empty}'::jsonb"), nullable=False
    )


def _triggers(values: str) -> None:
    # op.f keeps the naming convention from prefixing a name that already has its prefix.
    op.drop_constraint(op.f(TRIGGER_CHECK), "match_runs", type_="check")
    op.create_check_constraint(op.f(TRIGGER_CHECK), "match_runs", f"trigger IN ({values})")


def upgrade() -> None:
    app_role = get_settings().db_app_role

    t = "reactivation_campaigns"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("months", sa.Integer(), nullable=False),
        sa.Column(
            "job_ids",
            postgresql.ARRAY(sa.Uuid()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column("channel_mode", sa.String(length=10), nullable=False),
        sa.Column("sms_body", sa.Text(), nullable=True),
        sa.Column("email_subject", sa.String(length=200), nullable=True),
        sa.Column("email_body", sa.Text(), nullable=True),
        sa.Column("batch_size", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="draft", nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("months BETWEEN 1 AND 60", name=f"ck_{t}_months_range"),
        sa.CheckConstraint("batch_size BETWEEN 1 AND 50", name=f"ck_{t}_batch_size_range"),
        sa.CheckConstraint(
            "channel_mode IN ('auto', 'sms', 'email')", name=f"ck_{t}_channel_mode_values"
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'closed')",
            name=f"ck_{t}_reactivation_campaign_status",
        ),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        _fk(t, "created_by_user_id", "users"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_created", t, ["agency_id", "created_at"])

    t = "reactivation_recipients"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("token", sa.String(length=32), server_default=sa.text(NEW_TOKEN), nullable=False),
        sa.Column("channel", sa.String(length=10), nullable=False),
        _jsonb("fit_jobs", "[]"),
        sa.Column("best_score", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("response", sa.String(length=12), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("channel IN ('sms', 'email')", name=f"ck_{t}_reactivation_channel"),
        sa.CheckConstraint(
            "response IS NULL OR response IN ('open', 'not_looking', 'opted_out')",
            name=f"ck_{t}_reactivation_response",
        ),
        sa.CheckConstraint("(response IS NULL) = (responded_at IS NULL)", name=f"ck_{t}_response_has_time"),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        sa.UniqueConstraint("token", name=f"uq_{t}_token"),
        sa.UniqueConstraint("message_id", name=f"uq_{t}_message_id"),
        sa.UniqueConstraint("campaign_id", "candidate_id", name=f"uq_{t}_campaign_candidate"),
        _fk(t, "campaign_id", "reactivation_campaigns"),
        _fk(t, "candidate_id", "candidates"),
        _fk(t, "message_id", "outreach_messages"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_candidate", t, ["agency_id", "candidate_id"])
    op.create_index(f"ix_{t}_agency_campaign", t, ["agency_id", "campaign_id"])

    t = "reactivation_changes"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("recipient_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.Column("field", sa.String(length=30), nullable=False),
        _jsonb("old_value", "{}"),
        _jsonb("new_value", "{}"),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("decided_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "source IN ('link', 'reply_rules', 'reply_ai', 'recruiter')",
            name=f"ck_{t}_reactivation_source",
        ),
        sa.CheckConstraint(
            "status IN ('applied', 'pending', 'accepted', 'dismissed')",
            name=f"ck_{t}_reactivation_change_status",
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0 AND 1", name=f"ck_{t}_confidence_range"
        ),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        _fk(t, "recipient_id", "reactivation_recipients"),
        _fk(t, "candidate_id", "candidates"),
        _fk(t, "message_id", "outreach_messages"),
        _fk(t, "decided_by_user_id", "users"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_candidate", t, ["agency_id", "candidate_id", "created_at"])
    op.create_index(f"ix_{t}_agency_status", t, ["agency_id", "status"])

    for table in TABLES:
        enable_tenant_rls(table)

    create_lookup_function(
        *LINK_LOOKUP,
        returns="agency_id uuid, recipient_id uuid",
        body="SELECT r.agency_id, r.id FROM reactivation_recipients r WHERE r.token = p_token",
        app_role=app_role,
    )
    _triggers(NEW_TRIGGERS)


def downgrade() -> None:
    op.execute("UPDATE match_runs SET trigger = 'manual' WHERE trigger = 'candidate_open'")
    _triggers(OLD_TRIGGERS)
    drop_lookup_function(*LINK_LOOKUP)
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    for table in reversed(TABLES):
        op.drop_table(table)
