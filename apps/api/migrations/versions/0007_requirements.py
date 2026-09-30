"""requirements: vendors, and external-requirement fields on job_orders (BS2)

Revision ID: 0007
Revises: 0006
Create Date: 2026-09-29

The source_id and raw_posting_id references to BS1's tables come in a later migration.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.rls import disable_tenant_rls, enable_tenant_rls

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WORK_AUTH = (
    "'us_citizen', 'green_card', 'gc_ead', 'h1b', 'h4_ead', 'l2_ead', 'opt_ead', 'stem_opt_ead',"
    " 'cpt', 'tn', 'other'"
)


def _array(name: str) -> sa.Column:
    return sa.Column(name, postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "vendors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("company", sa.String(length=200), nullable=False),
        sa.Column("company_key", sa.String(length=200), nullable=False),
        sa.Column("domain", sa.String(length=253), nullable=True),
        sa.Column("contacts", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("tier", sa.SmallInteger(), nullable=True),
        sa.Column("response_rate", sa.Numeric(4, 3), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("tier BETWEEN 1 AND 3", name="ck_vendors_tier_range"),
        sa.CheckConstraint("response_rate BETWEEN 0 AND 1", name="ck_vendors_response_rate_range"),
        sa.ForeignKeyConstraint(
            ["agency_id"], ["agencies.id"], name="fk_vendors_agency_id_agencies", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_vendors"),
        sa.UniqueConstraint("agency_id", "id", name="uq_vendors_agency_id_id"),
        sa.UniqueConstraint("agency_id", "company_key", name="uq_vendors_agency_company_key"),
    )
    op.create_index("ix_vendors_agency_id", "vendors", ["agency_id"])
    op.create_index(
        "uq_vendors_agency_domain",
        "vendors",
        ["agency_id", "domain"],
        unique=True,
        postgresql_where=sa.text("domain IS NOT NULL"),
    )
    enable_tenant_rls("vendors")

    op.add_column(
        "job_orders",
        sa.Column("kind", sa.String(length=30), server_default="client_job_order", nullable=False),
    )
    op.add_column("job_orders", _array("work_auth_blocked"))
    op.add_column("job_orders", _array("tax_terms"))
    op.add_column("job_orders", sa.Column("c2c_confidence", sa.Numeric(3, 2), nullable=True))
    op.add_column("job_orders", sa.Column("third_party_ok", sa.Boolean(), nullable=True))
    op.add_column(
        "job_orders",
        sa.Column("classification", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    )
    op.add_column("job_orders", sa.Column("external_id", sa.String(length=500), nullable=True))
    op.add_column("job_orders", sa.Column("posting_url", sa.String(length=2000), nullable=True))
    op.add_column("job_orders", sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("job_orders", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("job_orders", sa.Column("vendor_id", sa.Uuid(), nullable=True))
    op.add_column("job_orders", sa.Column("vendor_contact_email", sa.String(length=320), nullable=True))
    op.add_column("job_orders", sa.Column("vendor_contact_name", sa.String(length=200), nullable=True))
    op.add_column("job_orders", sa.Column("end_client", sa.String(length=200), nullable=True))
    op.add_column("job_orders", sa.Column("apply_method", sa.String(length=20), nullable=True))
    op.add_column("job_orders", sa.Column("dedupe_group_id", sa.Uuid(), nullable=True))

    op.create_check_constraint(
        "ck_job_orders_job_kind", "job_orders", "kind IN ('client_job_order', 'external_requirement')"
    )
    op.create_check_constraint(
        "ck_job_orders_job_apply_method",
        "job_orders",
        "apply_method IN ('email', 'portal', 'easy_apply', 'unknown')",
    )
    op.create_check_constraint(
        "ck_job_orders_work_auth_blocked_values", "job_orders", f"work_auth_blocked <@ ARRAY[{WORK_AUTH}]::text[]"
    )
    op.create_check_constraint(
        "ck_job_orders_tax_terms_values", "job_orders", "tax_terms <@ ARRAY['c2c', 'w2', '1099']::text[]"
    )
    op.create_check_constraint(
        "ck_job_orders_c2c_confidence_range", "job_orders", "c2c_confidence BETWEEN 0 AND 1"
    )
    op.create_check_constraint(
        "ck_job_orders_requirement_has_apply_method",
        "job_orders",
        "(kind = 'external_requirement') = (apply_method IS NOT NULL)",
    )
    op.create_foreign_key(
        "fk_job_orders_vendor_id_same_agency",
        "job_orders",
        "vendors",
        ["agency_id", "vendor_id"],
        ["agency_id", "id"],
    )
    op.create_index("ix_job_orders_agency_kind_received", "job_orders", ["agency_id", "kind", "received_at"])
    op.create_index("ix_job_orders_agency_dedupe_group", "job_orders", ["agency_id", "dedupe_group_id"])
    op.create_index("ix_job_orders_agency_vendor", "job_orders", ["agency_id", "vendor_id"])


def downgrade() -> None:
    op.drop_index("ix_job_orders_agency_vendor", table_name="job_orders")
    op.drop_index("ix_job_orders_agency_dedupe_group", table_name="job_orders")
    op.drop_index("ix_job_orders_agency_kind_received", table_name="job_orders")
    op.drop_constraint("fk_job_orders_vendor_id_same_agency", "job_orders", type_="foreignkey")
    for name in (
        "ck_job_orders_requirement_has_apply_method",
        "ck_job_orders_c2c_confidence_range",
        "ck_job_orders_tax_terms_values",
        "ck_job_orders_work_auth_blocked_values",
        "ck_job_orders_job_apply_method",
        "ck_job_orders_job_kind",
    ):
        op.drop_constraint(name, "job_orders", type_="check")
    # Requirements are job orders a vendor posted; without these columns they'd look like
    # client job orders, so they go.
    op.execute("DELETE FROM job_orders WHERE kind = 'external_requirement'")
    for column in (
        "dedupe_group_id",
        "apply_method",
        "end_client",
        "vendor_contact_name",
        "vendor_contact_email",
        "vendor_id",
        "expires_at",
        "posted_at",
        "posting_url",
        "external_id",
        "classification",
        "third_party_ok",
        "c2c_confidence",
        "tax_terms",
        "work_auth_blocked",
        "kind",
    ):
        op.drop_column("job_orders", column)

    disable_tenant_rls("vendors")
    op.drop_index("uq_vendors_agency_domain", table_name="vendors")
    op.drop_index("ix_vendors_agency_id", table_name="vendors")
    op.drop_table("vendors")
