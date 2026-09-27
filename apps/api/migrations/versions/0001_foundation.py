"""foundation: agencies, users, invites, activities, app-role grants and row-level security

Revision ID: 0001
Revises:
Create Date: 2026-09-27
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

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = "('owner', 'admin', 'recruiter')"
LOGIN_LOOKUP = ("lookup_login", [("p_email", "text")])
INVITE_LOOKUP = ("lookup_invite", [("p_token_hash", "text")])


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _same_agency_fk(table: str, column: str) -> sa.ForeignKeyConstraint:
    # Postgres FK checks ignore RLS; the composite key keeps references inside one agency.
    return sa.ForeignKeyConstraint(
        ["agency_id", column], ["users.agency_id", "users.id"], name=f"fk_{table}_{column}_same_agency"
    )


def upgrade() -> None:
    app_role = get_settings().db_app_role
    # Every table the owner creates from now on is usable by the app role (subject to RLS).
    op.execute(
        f'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
        f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "{app_role}"'
    )

    op.create_table(
        "agencies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("plan", sa.String(length=50), server_default="trial", nullable=False),
        sa.Column("settings", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agencies")),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(f"role IN {ROLES}", name=op.f("ck_users_user_role")),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.ForeignKeyConstraint(["agency_id"], ["agencies.id"], name=op.f("fk_users_agency_id_agencies"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.UniqueConstraint("agency_id", "id", name="uq_users_agency_id_id"),
    )
    op.create_index(op.f("ix_users_agency_id"), "users", ["agency_id"])

    op.create_table(
        "invites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("token_nonce", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("invited_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_user_id", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(f"role IN {ROLES}", name=op.f("ck_invites_invite_role")),
        sa.CheckConstraint("role <> 'owner'", name=op.f("ck_invites_role_not_owner")),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_invites_email_lowercase")),
        sa.ForeignKeyConstraint(["agency_id"], ["agencies.id"], name=op.f("fk_invites_agency_id_agencies"), ondelete="CASCADE"),
        _same_agency_fk("invites", "invited_by_user_id"),
        _same_agency_fk("invites", "accepted_user_id"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invites")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_invites_token_hash")),
    )
    op.create_index(op.f("ix_invites_agency_id"), "invites", ["agency_id"])
    op.create_index(
        "uq_invites_open_email",
        "invites",
        ["agency_id", "email"],
        unique=True,
        postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"),
    )

    op.create_table(
        "activities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("actor_type IN ('user', 'system', 'ai')", name=op.f("ck_activities_actor_type")),
        sa.ForeignKeyConstraint(["agency_id"], ["agencies.id"], name=op.f("fk_activities_agency_id_agencies"), ondelete="CASCADE"),
        _same_agency_fk("activities", "actor_user_id"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_activities")),
    )
    op.create_index("ix_activities_agency_occurred", "activities", ["agency_id", "occurred_at"])
    op.create_index("ix_activities_agency_entity", "activities", ["agency_id", "entity_type", "entity_id"])
    op.create_index("ix_activities_agency_action", "activities", ["agency_id", "action", "occurred_at"])

    enable_tenant_rls("agencies", column="id")
    for table in ("users", "invites", "activities"):
        enable_tenant_rls(table)

    # The event log is append-only for the app, and identities are deactivated, not deleted.
    op.execute(f'REVOKE UPDATE, DELETE ON activities FROM "{app_role}"')
    op.execute(f'REVOKE DELETE ON users, agencies FROM "{app_role}"')

    # The only cross-agency reads: find the tenant from a login email or an invite link.
    create_lookup_function(
        *LOGIN_LOOKUP,
        returns="user_id uuid, agency_id uuid, password_hash text, is_active boolean",
        body="SELECT u.id, u.agency_id, u.password_hash, u.is_active FROM users u"
        " WHERE u.email = p_email",
        app_role=app_role,
    )
    create_lookup_function(
        *INVITE_LOOKUP,
        returns="invite_id uuid, agency_id uuid",
        body="SELECT i.id, i.agency_id FROM invites i WHERE i.token_hash = p_token_hash",
        app_role=app_role,
    )


def downgrade() -> None:
    app_role = get_settings().db_app_role
    drop_lookup_function(*INVITE_LOOKUP)
    drop_lookup_function(*LOGIN_LOOKUP)
    for table in ("activities", "invites", "users"):
        disable_tenant_rls(table)
    disable_tenant_rls("agencies")
    op.drop_table("activities")
    op.drop_table("invites")
    op.drop_table("users")
    op.drop_table("agencies")
    op.execute(
        f'ALTER DEFAULT PRIVILEGES IN SCHEMA public '
        f'REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM "{app_role}"'
    )
