"""preparation: tailored resumes, verifications and RTR confirmations (BS4)

Revision ID: 0010
Revises: 0009
Create Date: 2026-09-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.rls import disable_tenant_rls, enable_tenant_rls

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("tailored_resumes", "verifications", "rtr_confirmations")


def _tenant(table: str) -> list:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["agency_id"], ["agencies.id"], name=f"fk_{table}_agency_id_agencies", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{table}_agency_id_id"),
    ]


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _same_agency_fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    # Postgres FK checks ignore RLS; the composite key keeps references inside one agency.
    return sa.ForeignKeyConstraint(
        ["agency_id", column], [f"{target}.agency_id", f"{target}.id"], name=f"fk_{table}_{column}_same_agency"
    )


def _pair(table: str) -> list:
    return [
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        _same_agency_fk(table, "candidate_id", "candidates"),
        _same_agency_fk(table, "job_id", "job_orders"),
    ]


def _jsonb(name: str, default: str) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text(default), nullable=False)


def upgrade() -> None:
    op.create_table(
        "tailored_resumes",
        *_tenant("tailored_resumes"),
        *_pair("tailored_resumes"),
        sa.Column("base_resume_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="generating", nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=True),
        _jsonb("content", "'{}'::jsonb"),
        _jsonb("diff", "'{}'::jsonb"),
        _jsonb("blocked", "'[]'::jsonb"),
        sa.Column("warning", sa.String(length=300), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("prompt_id", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('generating', 'draft', 'approved', 'failed')", name="ck_tailored_resumes_tailoring_status"
        ),
        sa.CheckConstraint("mode IN ('ai', 'rules')", name="ck_tailored_resumes_tailoring_mode"),
        sa.CheckConstraint(
            "(status = 'approved') = (approved_at IS NOT NULL)", name="ck_tailored_resumes_approved_has_time"
        ),
        _same_agency_fk("tailored_resumes", "base_resume_id", "candidate_resumes"),
        _same_agency_fk("tailored_resumes", "created_by_user_id", "users"),
        _same_agency_fk("tailored_resumes", "approved_by_user_id", "users"),
    )
    op.create_index("ix_tailored_resumes_agency_id", "tailored_resumes", ["agency_id"])
    op.create_index(
        "ix_tailored_resumes_agency_pair_created",
        "tailored_resumes",
        ["agency_id", "candidate_id", "job_id", "created_at"],
    )

    op.create_table(
        "verifications",
        *_tenant("verifications"),
        *_pair("verifications"),
        _jsonb("checks", "'[]'::jsonb"),
        sa.Column("passed_all", sa.Boolean(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("overridden_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("override_reason", sa.String(length=500), nullable=True),
        sa.Column("overridden_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("overridden_checks", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "(overridden_by_user_id IS NULL) = (override_reason IS NULL)"
            " AND (overridden_by_user_id IS NULL) = (overridden_at IS NULL)",
            name="ck_verifications_override_complete",
        ),
        _same_agency_fk("verifications", "created_by_user_id", "users"),
        _same_agency_fk("verifications", "overridden_by_user_id", "users"),
    )
    op.create_index("ix_verifications_agency_id", "verifications", ["agency_id"])
    op.create_index(
        "ix_verifications_agency_pair_created",
        "verifications",
        ["agency_id", "candidate_id", "job_id", "created_at"],
    )

    op.create_table(
        "rtr_confirmations",
        *_tenant("rtr_confirmations"),
        *_pair("rtr_confirmations"),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("confirmed_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "method IN ('email', 'phone', 'text', 'signed_document', 'other')", name="ck_rtr_confirmations_rtr_method"
        ),
        _same_agency_fk("rtr_confirmations", "confirmed_by_user_id", "users"),
        sa.UniqueConstraint("candidate_id", "job_id", name="uq_rtr_confirmations_pair"),
    )
    op.create_index("ix_rtr_confirmations_agency_id", "rtr_confirmations", ["agency_id"])

    for table in TABLES:
        enable_tenant_rls(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_rls(table)
        op.drop_table(table)
