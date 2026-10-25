"""consultant confirmation (mockup C): four yes/no/negotiating points and a public link

Revision ID: 0029
Revises: 0028
Create Date: 2026-10-25

Rollback: drop the table and the lookup function. Nothing else reads it, so the recruiter's
checklists and the consultant links are lost; the requirement and the vendor step are untouched.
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

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LINK_LOOKUP = ("lookup_confirmation_link", [("p_token", "text")])
ANSWER_COLUMNS = ("location", "work_type", "pay_rate", "availability")


def upgrade() -> None:
    columns = [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column(
            "token",
            sa.String(length=32),
            server_default=sa.text("replace(gen_random_uuid()::text, '-', '')"),
            nullable=False,
        ),
    ]
    columns += [sa.Column(name, sa.String(length=20), nullable=True) for name in ANSWER_COLUMNS]
    columns += [
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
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
    checks = [
        sa.CheckConstraint(
            f"{name} IN ('yes', 'no', 'negotiating')",
            name=f"ck_consultant_confirmations_consultant_answer_{name}",
        )
        for name in ANSWER_COLUMNS
    ]
    checks += [
        sa.CheckConstraint(
            "token ~ '^[0-9a-f]{32}$'", name="ck_consultant_confirmations_token_format"
        ),
        sa.CheckConstraint(
            "notes IS NULL OR length(notes) <= 1000",
            name="ck_consultant_confirmations_notes_length",
        ),
    ]
    op.create_table(
        "consultant_confirmations",
        *columns,
        sa.ForeignKeyConstraint(
            ["agency_id"],
            ["agencies.id"],
            name="fk_consultant_confirmations_agency_id_agencies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "job_id"],
            ["job_orders.agency_id", "job_orders.id"],
            name="fk_consultant_confirmations_agency_id_job_id_job_orders",
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "candidate_id"],
            ["candidates.agency_id", "candidates.id"],
            name="fk_consultant_confirmations_agency_id_candidate_id_candidates",
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "created_by_user_id"],
            ["users.agency_id", "users.id"],
            name="fk_consultant_confirmations_agency_id_created_by_user_id_users",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_consultant_confirmations"),
        sa.UniqueConstraint("agency_id", "id", name="uq_consultant_confirmations_agency_id_id"),
        sa.UniqueConstraint(
            "agency_id",
            "job_id",
            "candidate_id",
            name="uq_consultant_confirmations_agency_job_candidate",
        ),
        sa.UniqueConstraint("token", name="uq_consultant_confirmations_token"),
        *checks,
    )
    op.create_index(
        "ix_consultant_confirmations_agency_id", "consultant_confirmations", ["agency_id"]
    )
    enable_tenant_rls("consultant_confirmations")
    create_lookup_function(
        *LINK_LOOKUP,
        returns="agency_id uuid, confirmation_id uuid",
        body="SELECT c.agency_id, c.id FROM consultant_confirmations c WHERE c.token = p_token",
        app_role=get_settings().db_app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*LINK_LOOKUP)
    disable_tenant_rls("consultant_confirmations")
    op.drop_table("consultant_confirmations")
