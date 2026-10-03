"""prescreen: screens and their transcripts

Revision ID: 0015
Revises: 0014
Create Date: 2026-10-03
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

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("prescreens", "prescreen_turns")
LINK_LOOKUP = ("lookup_prescreen_link", [("p_token", "text")])
NEW_TOKEN = "replace(gen_random_uuid()::text, '-', '')"
STATUSES = "'active', 'completed', 'knocked_out', 'declined', 'expired', 'cancelled'"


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


def _jsonb(name: str, empty: str) -> sa.Column:
    return sa.Column(
        name, postgresql.JSONB(), server_default=sa.text(f"'{empty}'::jsonb"), nullable=False
    )


def upgrade() -> None:
    app_role = get_settings().db_app_role

    t = "prescreens"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("source_message_id", sa.Uuid(), nullable=True),
        sa.Column("link_message_id", sa.Uuid(), nullable=True),
        sa.Column("token", sa.String(length=32), server_default=sa.text(NEW_TOKEN), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        _jsonb("questions", "[]"),
        _jsonb("answers", "{}"),
        sa.Column("current_index", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("fit_score", sa.Integer(), nullable=True),
        _jsonb("red_flags", "[]"),
        _jsonb("summary", "[]"),
        _jsonb("knockouts", "[]"),
        sa.Column("block_reason", sa.String(length=30), nullable=True),
        sa.Column("prompt_id", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(f"status IN ({STATUSES})", name=f"ck_{t}_prescreen_status"),
        sa.CheckConstraint(
            "fit_score IS NULL OR fit_score BETWEEN 0 AND 100", name=f"ck_{t}_score_range"
        ),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        sa.UniqueConstraint("token", name=f"uq_{t}_token"),
        _fk(t, "job_id", "job_orders"),
        _fk(t, "candidate_id", "candidates"),
        _fk(t, "thread_id", "outreach_threads"),
        _fk(t, "source_message_id", "outreach_messages"),
        _fk(t, "link_message_id", "outreach_messages"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_job", t, ["agency_id", "job_id", "candidate_id"])
    op.create_index(
        f"uq_{t}_active",
        t,
        ["agency_id", "candidate_id", "job_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    t = "prescreen_turns"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("prescreen_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=10), nullable=False),
        sa.Column("question_key", sa.String(length=40), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "role IN ('assistant', 'candidate')", name=f"ck_{t}_prescreen_turn_role"
        ),
        sa.UniqueConstraint("prescreen_id", "position", name=f"uq_{t}_position"),
        _fk(t, "prescreen_id", "prescreens"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_prescreen", t, ["agency_id", "prescreen_id", "position"])

    for table in TABLES:
        enable_tenant_rls(table)

    create_lookup_function(
        *LINK_LOOKUP,
        returns="agency_id uuid, prescreen_id uuid",
        body="SELECT s.agency_id, s.id FROM prescreens s WHERE s.token = p_token",
        app_role=app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*LINK_LOOKUP)
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    for table in reversed(TABLES):
        op.drop_table(table)
