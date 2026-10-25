"""vendor contact step before Apply on a requirement (mockup B)

Revision ID: 0028
Revises: 0027
Create Date: 2026-10-25

Rollback: drop the table. Apply on a requirement becomes unlocked again, so a rollback
re-opens Apply for requirements whose vendor was never confirmed.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.rls import disable_tenant_rls, enable_tenant_rls

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vendor_contacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("sent_subject", sa.String(length=300), nullable=True),
        sa.Column("sent_body", sa.Text(), nullable=True),
        sa.Column("emailed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reply_note", sa.String(length=1000), nullable=True),
        sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_by_user_id", sa.Uuid(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["agency_id"],
            ["agencies.id"],
            name="fk_vendor_contacts_agency_id_agencies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "job_id"],
            ["job_orders.agency_id", "job_orders.id"],
            name="fk_vendor_contacts_agency_id_job_id_job_orders",
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "confirmed_by_user_id"],
            ["users.agency_id", "users.id"],
            name="fk_vendor_contacts_agency_id_confirmed_by_user_id_users",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_vendor_contacts"),
        sa.UniqueConstraint("agency_id", "id", name="uq_vendor_contacts_agency_id_id"),
        sa.UniqueConstraint("agency_id", "job_id", name="uq_vendor_contacts_agency_job"),
        sa.CheckConstraint(
            "status IN ('not_contacted', 'emailed', 'replied', 'confirmed_open')",
            name="ck_vendor_contacts_vendor_contact_status",
        ),
        sa.CheckConstraint(
            "(status = 'confirmed_open') = (confirmed_at IS NOT NULL)",
            name="ck_vendor_contacts_confirmed_has_time",
        ),
        sa.CheckConstraint(
            "status = 'not_contacted' OR emailed_at IS NOT NULL",
            name="ck_vendor_contacts_contacted_has_time",
        ),
    )
    op.create_index("ix_vendor_contacts_agency_id", "vendor_contacts", ["agency_id"])
    enable_tenant_rls("vendor_contacts")


def downgrade() -> None:
    disable_tenant_rls("vendor_contacts")
    op.drop_table("vendor_contacts")
