"""outreach: templates, threads, messages, batches, suppressions; agency SMS number; match
responses

Revision ID: 0014
Revises: 0013
Create Date: 2026-10-03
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

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "agency_sms_numbers",
    "message_templates",
    "outreach_batches",
    "outreach_threads",
    "outreach_messages",
    "contact_suppressions",
)
SMS_LOOKUP = ("lookup_sms_number", [("p_number", "text")])
REPLY_LOOKUP = ("lookup_reply_address", [("p_token", "text")])
LINK_LOOKUP = ("lookup_outreach_link", [("p_token", "text")])
DUE_LOOKUP = ("lookup_outreach_due", [("p_now", "timestamptz"), ("p_limit", "integer")])
NEW_TOKEN = "replace(gen_random_uuid()::text, '-', '')"
LABELS = "'interested', 'not_interested', 'question', 'wrong_number', 'opt_out', 'opt_in', 'other'"
CHANNELS = "'sms', 'email'"


def _timestamps() -> list[sa.Column]:
    return [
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


def _tenant(table: str) -> list:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["agency_id"],
            ["agencies.id"],
            name=f"fk_{table}_agency_id_agencies",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    # Postgres FK checks ignore RLS; the composite key keeps references inside one agency.
    return sa.ForeignKeyConstraint(
        ["agency_id", column],
        [f"{target}.agency_id", f"{target}.id"],
        name=f"fk_{table}_{column}_same_agency",
    )


def _check(table: str, name: str, column: str, values: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(f"{column} IN ({values})", name=f"ck_{table}_{name}")


def upgrade() -> None:
    app_role = get_settings().db_app_role

    op.add_column("agencies", sa.Column("sms_from_number", sa.String(length=20), nullable=True))
    op.create_unique_constraint("uq_agencies_sms_from_number", "agencies", ["sms_from_number"])
    op.add_column("matches", sa.Column("response", sa.String(length=20), nullable=True))
    op.add_column("matches", sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_matches_match_response",
        "matches",
        "response IN ('interested', 'not_interested', 'question', 'wrong_number', 'opt_out')",
    )

    t = "agency_sms_numbers"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("number", sa.String(length=20), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("number", name=f"uq_{t}_number"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])

    t = "message_templates"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        _check(t, "template_channel", "channel", CHANNELS),
        sa.CheckConstraint(
            "channel = 'email' OR subject IS NULL", name=f"ck_{t}_subject_email_only"
        ),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_channel", t, ["agency_id", "channel"])

    t = "outreach_batches"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("channel_mode", sa.String(length=10), nullable=False),
        sa.Column("personalize", sa.Boolean(), nullable=False),
        sa.Column("requested_count", sa.Integer(), nullable=False),
        sa.Column("queued_count", sa.Integer(), nullable=False),
        sa.Column(
            "skipped",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        *_timestamps(),
        _fk(t, "job_id", "job_orders"),
        _fk(t, "requested_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_job", t, ["agency_id", "job_id", "created_at"])

    t = "outreach_threads"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("address", sa.String(length=320), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "public_token", sa.String(length=32), server_default=sa.text(NEW_TOKEN), nullable=False
        ),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unread_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("needs_reply", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last_label", sa.String(length=20), nullable=True),
        *_timestamps(),
        _check(t, "thread_channel", "channel", CHANNELS),
        _check(t, "thread_label", "last_label", LABELS),
        _fk(t, "candidate_id", "candidates"),
        _fk(t, "owner_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        sa.UniqueConstraint("agency_id", "channel", "address", name=f"uq_{t}_address"),
        sa.UniqueConstraint("public_token", name=f"uq_{t}_public_token"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_last", t, ["agency_id", "last_message_at"])
    op.create_index(f"ix_{t}_agency_candidate", t, ["agency_id", "candidate_id"])

    t = "outreach_messages"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=True),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("template_id", sa.Uuid(), nullable=True),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("direction", sa.String(length=10), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("block_reason", sa.String(length=30), nullable=True),
        sa.Column("subject", sa.String(length=200), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("personalize", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("personalized", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("prompt_id", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("to_address", sa.String(length=320), nullable=False),
        sa.Column("from_address", sa.String(length=320), nullable=True),
        sa.Column("provider_message_id", sa.String(length=100), nullable=True),
        sa.Column("reply_token", sa.String(length=32), nullable=True),
        sa.Column("send_after", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("sent_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(length=20), nullable=True),
        sa.Column("label_confidence", sa.Float(), nullable=True),
        sa.Column("label_source", sa.String(length=10), nullable=True),
        sa.Column("label_reason", sa.String(length=200), nullable=True),
        *_timestamps(),
        _check(t, "message_channel", "channel", CHANNELS),
        _check(t, "message_direction", "direction", "'outbound', 'inbound'"),
        _check(t, "message_kind", "kind", "'outreach', 'reply', 'inbound'"),
        _check(
            t,
            "message_status",
            "status",
            "'scheduled', 'queued', 'sending', 'sent', 'delivered', 'failed', 'blocked', 'received'",
        ),
        _check(
            t,
            "message_block_reason",
            "block_reason",
            "'opted_out', 'no_consent', 'no_address', 'invalid_address', 'do_not_use', 'limit_reached',"
            " 'no_sms_number', 'no_postal_address', 'already_contacted'",
        ),
        _check(t, "message_label", "label", LABELS),
        _check(t, "message_label_source", "label_source", "'keyword', 'ai', 'rules', 'recruiter'"),
        sa.CheckConstraint(
            "(status = 'blocked') = (block_reason IS NOT NULL)", name=f"ck_{t}_blocked_has_reason"
        ),
        sa.CheckConstraint(
            "status <> 'scheduled' OR send_after IS NOT NULL", name=f"ck_{t}_scheduled_has_time"
        ),
        sa.CheckConstraint(
            "label_confidence IS NULL OR label_confidence BETWEEN 0 AND 1",
            name=f"ck_{t}_confidence_range",
        ),
        _fk(t, "thread_id", "outreach_threads"),
        _fk(t, "candidate_id", "candidates"),
        _fk(t, "job_id", "job_orders"),
        _fk(t, "batch_id", "outreach_batches"),
        _fk(t, "template_id", "message_templates"),
        _fk(t, "sent_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        sa.UniqueConstraint("reply_token", name=f"uq_{t}_reply_token"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_thread", t, ["agency_id", "thread_id", "created_at"])
    op.create_index(f"ix_{t}_agency_job", t, ["agency_id", "job_id", "candidate_id"])
    op.create_index(f"ix_{t}_agency_candidate", t, ["agency_id", "candidate_id", "created_at"])
    op.create_index(f"ix_{t}_provider_id", t, ["agency_id", "provider_message_id"])
    op.create_index(
        f"uq_{t}_inbound_provider_id",
        t,
        ["agency_id", "provider_message_id"],
        unique=True,
        postgresql_where=sa.text("direction = 'inbound' AND provider_message_id IS NOT NULL"),
    )
    op.create_index(
        f"ix_{t}_pending",
        t,
        ["status", "send_after"],
        postgresql_where=sa.text("status IN ('scheduled', 'queued', 'sending')"),
    )
    op.create_index(
        f"ix_{t}_unlabelled",
        t,
        ["updated_at"],
        postgresql_where=sa.text("status = 'received' AND label IS NULL"),
    )

    t = "contact_suppressions"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("address", sa.String(length=320), nullable=False),
        sa.Column("reason", sa.String(length=20), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.Column(
            "cleared_candidate_ids",
            postgresql.ARRAY(sa.Uuid()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column("lifted_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        _check(t, "suppression_channel", "channel", CHANNELS),
        _check(
            t,
            "suppression_reason",
            "reason",
            "'stop', 'opt_out_reply', 'unsubscribe', 'wrong_number', 'carrier'",
        ),
        _fk(t, "message_id", "outreach_messages"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(
        f"uq_{t}_active",
        t,
        ["agency_id", "channel", "address"],
        unique=True,
        postgresql_where=sa.text("lifted_at IS NULL"),
    )

    for table in TABLES:
        enable_tenant_rls(table)

    create_lookup_function(
        *SMS_LOOKUP,
        returns="agency_id uuid",
        # Every number the agency ever texted from, so replies to an old number still land.
        body="SELECT n.agency_id FROM agency_sms_numbers n WHERE n.number = p_number",
        app_role=app_role,
    )
    create_lookup_function(
        *REPLY_LOOKUP,
        returns="agency_id uuid, message_id uuid",
        body="SELECT m.agency_id, m.id FROM outreach_messages m WHERE m.reply_token = p_token",
        app_role=app_role,
    )
    create_lookup_function(
        *LINK_LOOKUP,
        returns="agency_id uuid, thread_id uuid",
        body="SELECT t.agency_id, t.id FROM outreach_threads t WHERE t.public_token = p_token",
        app_role=app_role,
    )
    # Texts whose quiet hours are over, queued or sending messages whose task was lost, and
    # replies whose classify task was lost.
    create_lookup_function(
        *DUE_LOOKUP,
        returns="agency_id uuid, message_id uuid",
        body=(
            "SELECT m.agency_id, m.id FROM outreach_messages m"
            " WHERE (m.status = 'scheduled' AND m.send_after <= p_now)"
            " OR (m.status = 'queued' AND m.updated_at < p_now - interval '10 minutes')"
            " OR (m.status = 'sending' AND m.updated_at < p_now - interval '15 minutes')"
            " OR (m.status = 'received' AND m.label IS NULL"
            " AND m.updated_at < p_now - interval '5 minutes')"
            " ORDER BY m.send_after NULLS FIRST LIMIT p_limit"
        ),
        app_role=app_role,
    )


def downgrade() -> None:
    for lookup in (DUE_LOOKUP, LINK_LOOKUP, REPLY_LOOKUP, SMS_LOOKUP):
        drop_lookup_function(*lookup)
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    for table in reversed(TABLES):
        op.drop_table(table)
    op.drop_constraint("ck_matches_match_response", "matches", type_="check")
    op.drop_column("matches", "responded_at")
    op.drop_column("matches", "response")
    op.drop_constraint("uq_agencies_sms_from_number", "agencies", type_="unique")
    op.drop_column("agencies", "sms_from_number")
