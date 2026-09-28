"""matching: job embeddings, match runs and matches

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from migrations.rls import disable_tenant_rls, enable_tenant_rls

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("job_embeddings", "match_runs", "matches")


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


def upgrade() -> None:
    op.create_table(
        "job_embeddings",
        *_tenant("job_embeddings"),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("embedding", Vector(1024), nullable=False),
        *_timestamps(),
        _same_agency_fk("job_embeddings", "job_id", "job_orders"),
        sa.UniqueConstraint("job_id", name="uq_job_embeddings_job_id"),
    )
    op.create_index("ix_job_embeddings_agency_id", "job_embeddings", ["agency_id"])

    op.create_table(
        "match_runs",
        *_tenant("match_runs"),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="queued", nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("inputs_sha256", sa.String(length=64), nullable=True),
        sa.Column("ranker", sa.String(length=10), nullable=True),
        sa.Column("used_embeddings", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("prompt_id", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("candidates_total", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("eligible_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("retrieved_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("ranked_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        _jsonb("excluded", "'{}'::jsonb"),
        _jsonb("timings", "'{}'::jsonb"),
        sa.Column("warning", sa.String(length=300), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("status IN ('queued', 'completed', 'failed')", name="ck_match_runs_match_run_status"),
        sa.CheckConstraint(
            "trigger IN ('activation', 'reactivation', 'manual')", name="ck_match_runs_match_run_trigger"
        ),
        sa.CheckConstraint("ranker IN ('ai', 'rules')", name="ck_match_runs_match_ranker"),
        _same_agency_fk("match_runs", "job_id", "job_orders"),
        _same_agency_fk("match_runs", "requested_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name="uq_match_runs_agency_id_id"),
    )
    op.create_index("ix_match_runs_agency_id", "match_runs", ["agency_id"])
    op.create_index("ix_match_runs_agency_job_created", "match_runs", ["agency_id", "job_id", "created_at"])

    op.create_table(
        "matches",
        *_tenant("matches"),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("scored_by", sa.String(length=10), nullable=False),
        sa.Column("rules_score", sa.Integer(), nullable=False),
        sa.Column("similarity", sa.Float(), nullable=True),
        _jsonb("reasons", "'{}'::jsonb"),
        _jsonb("skill_coverage", "'[]'::jsonb"),
        sa.Column("flags", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="new", nullable=False),
        sa.Column("rejection_reason", sa.String(length=30), nullable=True),
        sa.Column("rejection_note", sa.String(length=500), nullable=True),
        sa.Column("decided_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("contacted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("contact_channel", sa.String(length=10), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("scored_by IN ('ai', 'rules')", name="ck_matches_match_scored_by"),
        sa.CheckConstraint(
            "status IN ('new', 'shortlisted', 'rejected', 'contacted')", name="ck_matches_match_status"
        ),
        sa.CheckConstraint(
            "rejection_reason IN ('missing_skills', 'not_enough_experience', 'rate_too_high', 'location',"
            " 'work_authorization', 'not_available', 'not_interested', 'other')",
            name="ck_matches_match_rejection_reason",
        ),
        sa.CheckConstraint(
            "contact_channel IN ('phone', 'email', 'sms', 'other')", name="ck_matches_match_contact_channel"
        ),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="ck_matches_score_range"),
        sa.CheckConstraint(
            "(status = 'rejected') = (rejection_reason IS NOT NULL)", name="ck_matches_rejection_has_reason"
        ),
        _same_agency_fk("matches", "job_id", "job_orders"),
        _same_agency_fk("matches", "candidate_id", "candidates"),
        _same_agency_fk("matches", "run_id", "match_runs"),
        _same_agency_fk("matches", "decided_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name="uq_matches_agency_id_id"),
        sa.UniqueConstraint("job_id", "candidate_id", name="uq_matches_job_candidate"),
    )
    op.create_index("ix_matches_agency_id", "matches", ["agency_id"])
    op.create_index("ix_matches_agency_job_status", "matches", ["agency_id", "job_id", "status"])
    op.create_index("ix_matches_agency_candidate", "matches", ["agency_id", "candidate_id"])

    for table in TABLES:
        enable_tenant_rls(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    op.drop_table("matches")
    op.drop_table("match_runs")
    op.drop_table("job_embeddings")
