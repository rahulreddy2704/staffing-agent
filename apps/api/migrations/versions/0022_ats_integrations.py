"""ATS integrations: Bullhorn, Ceipal, JobDiva

Revision ID: 0022
Revises: 0017
Create Date: 2026-10-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.rls import enable_tenant_rls

revision: str = "0022"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ats_connections",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("agency_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column(
            "config", sa.JSON(), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("secret_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'disconnected'"),
            nullable=False,
        ),
        sa.Column(
            "cursor", sa.JSON(), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.String(length=1000), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "provider IN ('bullhorn', 'ceipal', 'jobdiva')",
            name=op.f("ck_ats_provider"),
        ),
        sa.CheckConstraint(
            "status IN ('connected', 'disconnected', 'failed')",
            name=op.f("ck_ats_status"),
        ),
        sa.ForeignKeyConstraint(
            ["agency_id"],
            ["agencies.id"],
            name=op.f("fk_ats_connections_agency_id_agencies"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ats_connections")),
        sa.UniqueConstraint(
            "agency_id", "id", name=op.f("uq_ats_connections_agency_id_id")
        ),
        sa.UniqueConstraint(
            "agency_id",
            "provider",
            name=op.f("uq_ats_connections_agency_provider"),
        ),
    )
    op.create_table(
        "ats_runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("agency_id", sa.UUID(), nullable=False),
        sa.Column("connection_id", sa.UUID(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=False),
        sa.Column("pulled_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("pushed_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_log", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["agency_id", "connection_id"],
            ["ats_connections.agency_id", "ats_connections.id"],
            name=op.f("fk_ats_runs_agency_connection_ats_connections"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ats_runs")),
        sa.UniqueConstraint("agency_id", "id", name=op.f("uq_ats_runs_agency_id_id")),
    )
    op.create_index(
        op.f("ix_ats_runs_agency_connection_started"),
        "ats_runs",
        ["agency_id", "connection_id", "started_at"],
    )
    op.create_table(
        "ats_external_links",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("agency_id", sa.UUID(), nullable=False),
        sa.Column("connection_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("local_id", sa.UUID(), nullable=False),
        sa.Column("external_id", sa.String(length=500), nullable=False),
        sa.Column("last_external_hash", sa.String(length=64), nullable=True),
        sa.Column("synced_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "entity_type IN ('candidate', 'job', 'submittal')", name=op.f("ck_ats_entity_type")
        ),
        sa.ForeignKeyConstraint(
            ["agency_id", "connection_id"],
            ["ats_connections.agency_id", "ats_connections.id"],
            name=op.f("fk_ats_external_links_agency_connection_ats_connections"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ats_external_links")),
        sa.UniqueConstraint("agency_id", "id", name=op.f("uq_ats_external_links_agency_id_id")),
        sa.UniqueConstraint(
            "agency_id",
            "provider",
            "entity_type",
            "external_id",
            name=op.f("uq_ats_external_links_composite"),
        ),
    )

    enable_tenant_rls("ats_connections")
    enable_tenant_rls("ats_runs")
    enable_tenant_rls("ats_external_links")


def downgrade() -> None:
    op.drop_table("ats_external_links")
    op.drop_table("ats_runs")
    op.drop_table("ats_connections")
