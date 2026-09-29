"""sources: requirement sources, their runs and the raw postings they fetch (BS1)

Revision ID: 0006
Revises: 0005
Create Date: 2026-09-29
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

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("sources", "source_runs", "raw_postings")
DUE_LOOKUP = ("lookup_due_sources", [("p_now", "timestamptz"), ("p_limit", "integer")])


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


def _jsonb(name: str) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False)


def _count(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), server_default=sa.text("0"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "sources",
        *_tenant("sources"),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("adapter", sa.String(length=20), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        _jsonb("config"),
        sa.Column("secret_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("schedule_minutes", sa.Integer(), server_default=sa.text("120"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        _jsonb("cursor"),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.String(length=20), nullable=True),
        sa.Column("last_error", sa.String(length=1000), nullable=True),
        _count("consecutive_failures"),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "adapter IN ('email_inbox', 'dice', 'indeed', 'linkedin')", name="ck_sources_source_adapter"
        ),
        sa.CheckConstraint("provider IN ('imap', 'apify', 'theirstack')", name="ck_sources_source_provider"),
        sa.CheckConstraint("last_status IN ('succeeded', 'failed')", name="ck_sources_source_status"),
        sa.CheckConstraint("schedule_minutes BETWEEN 15 AND 1440", name="ck_sources_schedule_range"),
        sa.CheckConstraint("consecutive_failures >= 0", name="ck_sources_failures_not_negative"),
        _same_agency_fk("sources", "created_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name="uq_sources_agency_id_id"),
        sa.UniqueConstraint("agency_id", "name", name="uq_sources_agency_name"),
    )
    op.create_index("ix_sources_agency_id", "sources", ["agency_id"])
    op.create_index("ix_sources_due", "sources", ["next_run_at"], postgresql_where=sa.text("enabled"))

    op.create_table(
        "source_runs",
        *_tenant("source_runs"),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=True),
        _count("fetched_count"),
        _count("created_count"),
        _count("duplicate_count"),
        _count("skipped_count"),
        sa.Column("error", sa.String(length=1000), nullable=True),
        _jsonb("details"),
        *_timestamps(),
        sa.CheckConstraint("trigger IN ('schedule', 'manual')", name="ck_source_runs_source_run_trigger"),
        sa.CheckConstraint("status IN ('succeeded', 'failed')", name="ck_source_runs_source_run_status"),
        _same_agency_fk("source_runs", "source_id", "sources"),
        _same_agency_fk("source_runs", "requested_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name="uq_source_runs_agency_id_id"),
    )
    op.create_index("ix_source_runs_agency_id", "source_runs", ["agency_id"])
    op.create_index(
        "ix_source_runs_agency_source_started", "source_runs", ["agency_id", "source_id", "started_at"]
    )

    op.create_table(
        "raw_postings",
        *_tenant("raw_postings"),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=500), nullable=False),
        sa.Column("source_message_id", sa.String(length=300), nullable=True),
        sa.Column("url", sa.String(length=2000), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=True),
        sa.Column("company", sa.String(length=200), nullable=True),
        sa.Column("location_text", sa.String(length=200), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("sender_email", sa.String(length=320), nullable=True),
        sa.Column("sender_name", sa.String(length=200), nullable=True),
        _jsonb("raw"),
        sa.Column("file_key", sa.String(length=300), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        *_timestamps(),
        _same_agency_fk("raw_postings", "source_id", "sources"),
        _same_agency_fk("raw_postings", "run_id", "source_runs"),
        sa.UniqueConstraint("agency_id", "id", name="uq_raw_postings_agency_id_id"),
        sa.UniqueConstraint("agency_id", "content_hash", name="uq_raw_postings_content_hash"),
        sa.UniqueConstraint(
            "agency_id", "source_id", "external_id", name="uq_raw_postings_source_external_id"
        ),
    )
    op.create_index("ix_raw_postings_agency_id", "raw_postings", ["agency_id"])
    op.create_index("ix_raw_postings_agency_fetched", "raw_postings", ["agency_id", "fetched_at"])
    op.create_index(
        "ix_raw_postings_agency_source_fetched", "raw_postings", ["agency_id", "source_id", "fetched_at"]
    )
    op.create_index("ix_raw_postings_agency_message", "raw_postings", ["agency_id", "source_message_id"])

    for table in TABLES:
        enable_tenant_rls(table)

    # The scheduler runs outside any agency: it finds due sources here (ids only), then opens a
    # tenant session per source.
    create_lookup_function(
        *DUE_LOOKUP,
        returns="agency_id uuid, source_id uuid",
        body=(
            "SELECT s.agency_id, s.id FROM sources s"
            " WHERE s.enabled AND s.next_run_at <= p_now ORDER BY s.next_run_at LIMIT p_limit"
        ),
        app_role=get_settings().db_app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*DUE_LOOKUP)
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    op.drop_table("raw_postings")
    op.drop_table("source_runs")
    op.drop_table("sources")
