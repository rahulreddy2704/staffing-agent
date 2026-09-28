"""jobs: clients, job orders, intake emails, and each agency's inbound email address

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-28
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

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("clients", "job_orders", "job_intake_emails")
INBOUND_LOOKUP = ("lookup_inbound_address", [("p_token", "text")])
WORK_AUTH_VALUES = (
    "'us_citizen', 'green_card', 'gc_ead', 'h1b', 'h4_ead', 'l2_ead', 'opt_ead', 'cpt', 'tn', 'other'"
)
SEARCH_VECTOR = (
    "setweight(to_tsvector('english', coalesce(title, '')), 'A')"
    " || setweight(to_tsvector('english', sp_array_text(must_have_skills)), 'B')"
    " || setweight(to_tsvector('english', sp_array_text(nice_to_have_skills)), 'C')"
    " || setweight(to_tsvector('simple', coalesce(city, '') || ' ' || coalesce(state, '')), 'C')"
    " || setweight(to_tsvector('english', coalesce(description_raw, '')), 'D')"
)
NEW_TOKEN = "replace(gen_random_uuid()::text, '-', '')"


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


def _text_array(name: str) -> sa.Column:
    return sa.Column(name, postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False)


def upgrade() -> None:
    app_role = get_settings().db_app_role

    # Every agency gets a random inbound address token; existing agencies are backfilled.
    op.add_column(
        "agencies",
        sa.Column("inbound_email_token", sa.String(length=32), server_default=sa.text(NEW_TOKEN), nullable=False),
    )
    op.create_unique_constraint("uq_agencies_inbound_email_token", "agencies", ["inbound_email_token"])

    op.create_table(
        "clients",
        *_tenant("clients"),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("name_key", sa.String(length=200), nullable=False),
        sa.Column("website", sa.String(length=300), nullable=True),
        sa.Column("contacts", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("agency_id", "id", name="uq_clients_agency_id_id"),
        sa.UniqueConstraint("agency_id", "name_key", name="uq_clients_agency_name_key"),
    )
    op.create_index("ix_clients_agency_id", "clients", ["agency_id"])

    op.create_table(
        "job_orders",
        *_tenant("job_orders"),
        sa.Column("client_id", sa.Uuid(), nullable=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("priority", sa.String(length=10), server_default="normal", nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("description_raw", sa.Text(), nullable=True),
        sa.Column("parse_status", sa.String(length=10), nullable=True),
        sa.Column("parse_error", sa.String(length=500), nullable=True),
        sa.Column("parsed_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("prompt_id", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("parsed_at", sa.DateTime(timezone=True), nullable=True),
        _text_array("must_have_skills"),
        _text_array("nice_to_have_skills"),
        sa.Column("min_years_experience", sa.Numeric(4, 1), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("state", sa.String(length=100), nullable=True),
        sa.Column("country", sa.String(length=100), nullable=True),
        sa.Column("remote_type", sa.String(length=10), nullable=True),
        sa.Column("employment_type", sa.String(length=20), nullable=True),
        sa.Column("duration_text", sa.String(length=100), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("openings", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("bill_rate", sa.Numeric(10, 2), nullable=True),
        sa.Column("pay_rate_min", sa.Numeric(10, 2), nullable=True),
        sa.Column("pay_rate_max", sa.Numeric(10, 2), nullable=True),
        sa.Column("rate_unit", sa.String(length=10), nullable=True),
        _text_array("work_auth_allowed"),
        sa.Column("c2c_allowed", sa.Boolean(), nullable=True),
        sa.Column("interview_process", sa.Text(), nullable=True),
        _text_array("edited_fields"),
        sa.Column("search_vector", postgresql.TSVECTOR(), sa.Computed(SEARCH_VECTOR, persisted=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'on_hold', 'filled', 'closed')", name="ck_job_orders_job_status"
        ),
        sa.CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="ck_job_orders_job_priority"),
        sa.CheckConstraint("source IN ('manual', 'paste', 'email')", name="ck_job_orders_job_source"),
        sa.CheckConstraint("parse_status IN ('queued', 'parsed', 'failed')", name="ck_job_orders_job_parse_status"),
        sa.CheckConstraint("remote_type IN ('onsite', 'hybrid', 'remote')", name="ck_job_orders_remote_type"),
        sa.CheckConstraint(
            "employment_type IN ('contract', 'contract_to_hire', 'direct_hire')",
            name="ck_job_orders_employment_type",
        ),
        sa.CheckConstraint("rate_unit IN ('hour', 'year')", name="ck_job_orders_job_rate_unit"),
        sa.CheckConstraint("openings >= 1", name="ck_job_orders_openings_positive"),
        sa.CheckConstraint(
            "coalesce(bill_rate, 0) >= 0 AND coalesce(pay_rate_min, 0) >= 0"
            " AND coalesce(pay_rate_max, 0) >= 0",
            name="ck_job_orders_rates_not_negative",
        ),
        sa.CheckConstraint(
            "pay_rate_min IS NULL OR pay_rate_max IS NULL OR pay_rate_min <= pay_rate_max",
            name="ck_job_orders_pay_range_ordered",
        ),
        sa.CheckConstraint(
            "rate_unit IS NOT NULL"
            " OR (bill_rate IS NULL AND pay_rate_min IS NULL AND pay_rate_max IS NULL)",
            name="ck_job_orders_rates_have_unit",
        ),
        sa.CheckConstraint(
            f"work_auth_allowed <@ ARRAY[{WORK_AUTH_VALUES}]::text[]", name="ck_job_orders_work_auth_values"
        ),
        _same_agency_fk("job_orders", "client_id", "clients"),
        _same_agency_fk("job_orders", "owner_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name="uq_job_orders_agency_id_id"),
    )
    op.create_index("ix_job_orders_agency_id", "job_orders", ["agency_id"])
    op.create_index("ix_job_orders_agency_status_received", "job_orders", ["agency_id", "status", "received_at"])
    op.create_index("ix_job_orders_agency_owner", "job_orders", ["agency_id", "owner_user_id"])
    op.create_index("ix_job_orders_agency_client", "job_orders", ["agency_id", "client_id"])
    op.create_index("ix_job_orders_search_vector", "job_orders", ["search_vector"], postgresql_using="gin")

    op.create_table(
        "job_intake_emails",
        *_tenant("job_intake_emails"),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.String(length=300), nullable=False),
        sa.Column("from_email", sa.String(length=320), nullable=True),
        sa.Column("from_name", sa.String(length=200), nullable=True),
        sa.Column("subject", sa.String(length=500), nullable=True),
        sa.Column("spf", sa.String(length=50), nullable=True),
        sa.Column("dkim", sa.String(length=300), nullable=True),
        _text_array("attachment_names"),
        sa.Column("file_key", sa.String(length=300), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        _same_agency_fk("job_intake_emails", "job_id", "job_orders"),
        sa.UniqueConstraint("agency_id", "message_id", name="uq_job_intake_emails_message_id"),
        sa.UniqueConstraint("job_id", name="uq_job_intake_emails_job_id"),
    )
    op.create_index("ix_job_intake_emails_agency_id", "job_intake_emails", ["agency_id"])

    for table in TABLES:
        enable_tenant_rls(table)

    # Inbound email arrives before the agency is known: find it from the address token.
    create_lookup_function(
        *INBOUND_LOOKUP,
        returns="agency_id uuid",
        body="SELECT a.id FROM agencies a WHERE a.inbound_email_token = p_token",
        app_role=app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*INBOUND_LOOKUP)
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    op.drop_table("job_intake_emails")
    op.drop_table("job_orders")
    op.drop_table("clients")
    op.drop_constraint("uq_agencies_inbound_email_token", "agencies", type_="unique")
    op.drop_column("agencies", "inbound_email_token")
