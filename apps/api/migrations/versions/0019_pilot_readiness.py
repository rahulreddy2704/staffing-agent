"""pilot readiness: password reset links and SMS consent evidence (R1)

Revision ID: 0017
Revises: 0016
Create Date: 2026-10-04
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

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T = "password_resets"
RESET_LOOKUP = ("lookup_password_reset", [("p_token_hash", "text")])
CONSENT_SOURCES = "'csv_import', 'manual', 'inbound_text', 'api'"


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    # Postgres FK checks ignore RLS; the composite key keeps references inside one agency.
    return sa.ForeignKeyConstraint(
        ["agency_id", column],
        [f"{target}.agency_id", f"{target}.id"],
        name=f"fk_{table}_{column}_same_agency",
    )


def _time(name: str, nullable: bool = True, default: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.text("now()") if default else None,
        nullable=nullable,
    )


def upgrade() -> None:
    app_role = get_settings().db_app_role
    op.create_table(
        T,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_nonce", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        _time("expires_at", nullable=False),
        _time("used_at"),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        _time("created_at", nullable=False, default=True),
        _time("updated_at", nullable=False, default=True),
        sa.ForeignKeyConstraint(
            ["agency_id"], ["agencies.id"], name=f"fk_{T}_agency_id_agencies", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=f"pk_{T}"),
        sa.UniqueConstraint("token_hash", name=f"uq_{T}_token_hash"),
        _fk(T, "user_id", "users"),
        _fk(T, "created_by_user_id", "users"),
    )
    op.create_index(f"ix_{T}_agency_id", T, ["agency_id"])
    op.create_index(
        "uq_password_resets_open_user",
        T,
        ["agency_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("used_at IS NULL"),
    )
    enable_tenant_rls(T)
    create_lookup_function(
        *RESET_LOOKUP,
        returns="reset_id uuid, agency_id uuid",
        body="SELECT r.id, r.agency_id FROM password_resets r WHERE r.token_hash = p_token_hash",
        app_role=app_role,
    )

    op.add_column("candidates", sa.Column("sms_consent_source", sa.String(20), nullable=True))
    op.add_column("candidates", _time("sms_consent_at"))
    op.add_column("candidates", sa.Column("sms_consent_by_user_id", sa.Uuid(), nullable=True))
    op.create_check_constraint(
        "ck_candidates_sms_consent_source",
        "candidates",
        f"sms_consent_source IN ({CONSENT_SOURCES})",
    )
    op.create_foreign_key(
        "fk_candidates_sms_consent_by_user_id_same_agency",
        "candidates",
        "users",
        ["agency_id", "sms_consent_by_user_id"],
        ["agency_id", "id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_candidates_sms_consent_by_user_id_same_agency", "candidates", type_="foreignkey"
    )
    op.drop_constraint("ck_candidates_sms_consent_source", "candidates", type_="check")
    op.drop_column("candidates", "sms_consent_by_user_id")
    op.drop_column("candidates", "sms_consent_at")
    op.drop_column("candidates", "sms_consent_source")
    drop_lookup_function(*RESET_LOOKUP)
    disable_tenant_rls(T)
    op.drop_table(T)
