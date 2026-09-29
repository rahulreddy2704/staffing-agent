"""hotlists: each bench consultant's ranked job orders, and the runs that rank them (BS3)

Revision ID: 0008
Revises: 0006
Create Date: 2026-09-29

The down revision is re-pointed to the real head before this is committed (BS2's 0007 lives
in its own worktree until then).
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

revision: str = "0008"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("hotlist_runs", "hotlist_items")
BENCH_LOOKUP = ("lookup_bench_agencies", [])
REJECTION_REASONS = (
    "'missing_skills', 'not_enough_experience', 'rate_too_high', 'location',"
    " 'work_authorization', 'not_available', 'not_interested', 'other'"
)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _tenant(table: str) -> list:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["agency_id"], ["agencies.id"], name=f"fk_{table}_agency_id_agencies", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def _same_agency_fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    # Postgres FK checks ignore RLS; the composite key keeps references inside one agency.
    return sa.ForeignKeyConstraint(
        ["agency_id", column], [f"{target}.agency_id", f"{target}.id"], name=f"fk_{table}_{column}_same_agency"
    )


def _jsonb(name: str, default: str) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text(default), nullable=False)


def _count(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), server_default=sa.text("0"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "hotlist_runs",
        *_tenant("hotlist_runs"),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="queued", nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("inputs_sha256", sa.String(length=64), nullable=True),
        sa.Column("ranker", sa.String(length=10), nullable=True),
        sa.Column("used_embeddings", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("prompt_id", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        _count("jobs_total"),
        _count("eligible_count"),
        _count("ranked_count"),
        _jsonb("excluded", "'{}'::jsonb"),
        _jsonb("timings", "'{}'::jsonb"),
        sa.Column("warning", sa.String(length=300), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("status IN ('queued', 'completed', 'failed')", name="ck_hotlist_runs_hotlist_run_status"),
        sa.CheckConstraint("trigger IN ('schedule', 'new_job', 'manual')", name="ck_hotlist_runs_hotlist_trigger"),
        sa.CheckConstraint("ranker IN ('ai', 'rules')", name="ck_hotlist_runs_hotlist_ranker"),
        _same_agency_fk("hotlist_runs", "candidate_id", "candidates"),
        _same_agency_fk("hotlist_runs", "requested_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name="uq_hotlist_runs_agency_id_id"),
    )
    op.create_index("ix_hotlist_runs_agency_id", "hotlist_runs", ["agency_id"])
    op.create_index(
        "ix_hotlist_runs_agency_candidate_created", "hotlist_runs", ["agency_id", "candidate_id", "created_at"]
    )
    op.create_index("ix_hotlist_runs_agency_batch", "hotlist_runs", ["agency_id", "batch_id"])
    op.create_index(
        "ix_hotlist_runs_agency_queued",
        "hotlist_runs",
        ["agency_id", "created_at"],
        postgresql_where=sa.text("status = 'queued'"),
    )

    op.create_table(
        "hotlist_items",
        *_tenant("hotlist_items"),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("scored_by", sa.String(length=10), nullable=False),
        sa.Column("rules_score", sa.Integer(), nullable=False),
        sa.Column("similarity", sa.Float(), nullable=True),
        _jsonb("reasons", "'{}'::jsonb"),
        _jsonb("skill_coverage", "'[]'::jsonb"),
        sa.Column("flags", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("assessed_sha256", sa.String(length=64), nullable=True),
        sa.Column("first_ranked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="new", nullable=False),
        sa.Column("rejection_reason", sa.String(length=30), nullable=True),
        sa.Column("rejection_note", sa.String(length=500), nullable=True),
        sa.Column("decided_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("scored_by IN ('ai', 'rules')", name="ck_hotlist_items_hotlist_scored_by"),
        sa.CheckConstraint(
            "status IN ('new', 'shortlisted', 'rejected')", name="ck_hotlist_items_hotlist_item_status"
        ),
        sa.CheckConstraint(
            f"rejection_reason IN ({REJECTION_REASONS})", name="ck_hotlist_items_hotlist_rejection_reason"
        ),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="ck_hotlist_items_score_range"),
        sa.CheckConstraint(
            "(status = 'rejected') = (rejection_reason IS NOT NULL)", name="ck_hotlist_items_rejection_has_reason"
        ),
        _same_agency_fk("hotlist_items", "candidate_id", "candidates"),
        _same_agency_fk("hotlist_items", "job_id", "job_orders"),
        _same_agency_fk("hotlist_items", "run_id", "hotlist_runs"),
        _same_agency_fk("hotlist_items", "decided_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name="uq_hotlist_items_agency_id_id"),
        sa.UniqueConstraint("candidate_id", "job_id", name="uq_hotlist_items_candidate_job"),
    )
    op.create_index("ix_hotlist_items_agency_id", "hotlist_items", ["agency_id"])
    op.create_index(
        "ix_hotlist_items_agency_candidate_status", "hotlist_items", ["agency_id", "candidate_id", "status"]
    )
    op.create_index("ix_hotlist_items_agency_job", "hotlist_items", ["agency_id", "job_id"])

    for table in TABLES:
        enable_tenant_rls(table)

    # The morning run starts outside any agency: it finds the agencies with a bench to market
    # here (ids only), then opens a tenant session per agency.
    create_lookup_function(
        *BENCH_LOOKUP,
        returns="agency_ids uuid[]",
        body=(
            "SELECT coalesce(array_agg(DISTINCT c.agency_id), '{}') FROM candidates c"
            " WHERE c.is_bench AND c.status = 'active' AND c.bench_status IN ('on_bench', 'marketing')"
        ),
        app_role=get_settings().db_app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*BENCH_LOOKUP)
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    op.drop_table("hotlist_items")
    op.drop_table("hotlist_runs")
