"""scheduling: calendar connections, interview offers, slots, interviews and notices (C8); a
`service` kind for outreach messages

Revision ID: 0019
Revises: 0017
Create Date: 2026-10-10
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
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "calendar_connections",
    "interview_offers",
    "interview_slots",
    "interviews",
    "interview_notices",
)
LINK_LOOKUP = ("lookup_interview_link", [("p_token", "text")])
DUE_LOOKUP = ("lookup_interview_due", [("p_now", "timestamptz"), ("p_limit", "integer")])
NEW_TOKEN = "replace(gen_random_uuid()::text, '-', '')"
OLD_KINDS = "'outreach', 'reply', 'inbound'"
NEW_KINDS = "'outreach', 'reply', 'service', 'inbound'"
CHANNELS = "'sms', 'email'"
PARTIES = "'candidate', 'recruiter', 'client'"
TYPES = "'phone', 'video', 'onsite'"

# Interviews to look at: one starting within 25 hours (a reminder may be due), a calendar
# change that didn't go out, a notice still queued after the task that sends it was lost.
# Agencies with Recruitment turned off are skipped.
DUE_BODY = (
    "SELECT i.agency_id, i.id FROM interviews i JOIN agencies a ON a.id = i.agency_id"
    " WHERE COALESCE(a.settings ->> 'recruitment_enabled', 'true') <> 'false'"
    " AND ((i.status = 'scheduled' AND i.starts_at > p_now"
    " AND i.starts_at <= p_now + interval '25 hours')"
    " OR ((i.calendar_synced_sequence IS NULL OR i.calendar_synced_sequence < i.sequence)"
    " AND i.updated_at < p_now - interval '2 minutes')"
    " OR EXISTS (SELECT 1 FROM interview_notices n WHERE n.interview_id = i.id"
    " AND n.status = 'queued' AND n.updated_at < p_now - interval '2 minutes'))"
    " ORDER BY i.starts_at LIMIT p_limit"
)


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


def _time(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _kind_check(values: str) -> None:
    # The plain name, as 0014 gave it: the naming convention prefixes it the same way again.
    name = "ck_outreach_messages_message_kind"
    op.drop_constraint(name, "outreach_messages", type_="check")
    op.create_check_constraint(name, "outreach_messages", f"kind IN ({values})")


def upgrade() -> None:
    app_role = get_settings().db_app_role
    _kind_check(NEW_KINDS)

    t = "calendar_connections"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=10), nullable=False),
        sa.Column("account_email", sa.String(length=320), nullable=True),
        sa.Column("calendar_id", sa.String(length=200), nullable=False),
        sa.Column("refresh_token_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("access_token_encrypted", sa.LargeBinary(), nullable=True),
        _time("access_expires_at"),
        sa.Column(
            "status", sa.String(length=10), server_default=sa.text("'connected'"), nullable=False
        ),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        _time("last_used_at"),
        *_timestamps(),
        _check(t, "calendar_provider", "provider", "'google', 'microsoft'"),
        _check(t, "calendar_connection_status", "status", "'connected', 'error'"),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        sa.UniqueConstraint("agency_id", "user_id", name=f"uq_{t}_user"),
        _fk(t, "user_id", "users"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])

    t = "interview_offers"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("token", sa.String(length=32), server_default=sa.text(NEW_TOKEN), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        _time("expires_at", nullable=False),
        sa.Column("interview_type", sa.String(length=10), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("meeting_link", sa.String(length=2000), nullable=True),
        sa.Column("location", sa.String(length=500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("client_contact_name", sa.String(length=200), nullable=True),
        sa.Column("client_contact_email", sa.String(length=320), nullable=True),
        sa.Column("thread_id", sa.Uuid(), nullable=True),
        sa.Column("link_message_id", sa.Uuid(), nullable=True),
        sa.Column("link_channel", sa.String(length=10), nullable=True),
        sa.Column("link_block_reason", sa.String(length=30), nullable=True),
        _time("other_times_requested_at"),
        sa.Column("other_times_note", sa.String(length=500), nullable=True),
        *_timestamps(),
        _check(t, "interview_offer_status", "status", "'open', 'booked', 'cancelled', 'expired'"),
        _check(t, "interview_offer_type", "interview_type", TYPES),
        _check(t, "interview_link_channel", "link_channel", CHANNELS),
        sa.CheckConstraint("duration_minutes BETWEEN 15 AND 480", name=f"ck_{t}_duration_range"),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        sa.UniqueConstraint("token", name=f"uq_{t}_token"),
        _fk(t, "submission_id", "submissions"),
        _fk(t, "job_id", "job_orders"),
        _fk(t, "candidate_id", "candidates"),
        _fk(t, "created_by_user_id", "users"),
        _fk(t, "thread_id", "outreach_threads"),
        _fk(t, "link_message_id", "outreach_messages"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_submission", t, ["agency_id", "submission_id"])
    op.create_index(f"ix_{t}_agency_status", t, ["agency_id", "status", "expires_at"])
    op.create_index(
        f"uq_{t}_open",
        t,
        ["agency_id", "submission_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )

    t = "interview_slots"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("offer_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        _time("starts_at", nullable=False),
        _time("ends_at", nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        *_timestamps(),
        _check(t, "interview_slot_status", "status", "'open', 'taken', 'withdrawn'"),
        sa.CheckConstraint("ends_at > starts_at", name=f"ck_{t}_ends_after_start"),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        sa.UniqueConstraint("offer_id", "starts_at", name=f"uq_{t}_offer_start"),
        _fk(t, "offer_id", "interview_offers"),
        _fk(t, "job_id", "job_orders"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_offer", t, ["agency_id", "offer_id", "starts_at"])
    op.create_index(
        f"uq_{t}_taken",
        t,
        ["agency_id", "job_id", "starts_at"],
        unique=True,
        postgresql_where=sa.text("status = 'taken'"),
    )

    t = "interviews"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("offer_id", sa.Uuid(), nullable=True),
        sa.Column("slot_id", sa.Uuid(), nullable=True),
        sa.Column("recruiter_user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("interview_type", sa.String(length=10), nullable=False),
        _time("starts_at", nullable=False),
        _time("ends_at", nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("meeting_link", sa.String(length=2000), nullable=True),
        sa.Column("location", sa.String(length=500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("client_contact_name", sa.String(length=200), nullable=True),
        sa.Column("client_contact_email", sa.String(length=320), nullable=True),
        sa.Column("uid", sa.String(length=120), nullable=False),
        sa.Column("sequence", sa.Integer(), server_default=sa.text("0"), nullable=False),
        _time("confirmed_at", nullable=False),
        sa.Column("booked_by", sa.String(length=10), nullable=False),
        sa.Column("calendar_provider", sa.String(length=20), nullable=True),
        sa.Column("calendar_event_id", sa.String(length=300), nullable=True),
        sa.Column("calendar_synced_sequence", sa.Integer(), nullable=True),
        sa.Column("calendar_error", sa.String(length=500), nullable=True),
        _time("cancelled_at"),
        sa.Column("cancelled_by", sa.String(length=10), nullable=True),
        sa.Column("cancel_reason", sa.String(length=500), nullable=True),
        _time("outcome_at"),
        sa.Column("outcome_by_user_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        _check(
            t,
            "interview_status",
            "status",
            "'scheduled', 'completed', 'cancelled', 'no_show_candidate', 'no_show_client'",
        ),
        _check(t, "interview_type", "interview_type", TYPES),
        _check(t, "interview_booked_by", "booked_by", PARTIES),
        _check(t, "interview_cancelled_by", "cancelled_by", PARTIES),
        sa.CheckConstraint("ends_at > starts_at", name=f"ck_{t}_ends_after_start"),
        sa.CheckConstraint("sequence >= 0", name=f"ck_{t}_sequence_not_negative"),
        sa.CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL)", name=f"ck_{t}_cancel_time"
        ),
        sa.CheckConstraint(
            "(status IN ('completed', 'no_show_candidate', 'no_show_client'))"
            " = (outcome_at IS NOT NULL)",
            name=f"ck_{t}_outcome_time",
        ),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        sa.UniqueConstraint("uid", name=f"uq_{t}_uid"),
        _fk(t, "submission_id", "submissions"),
        _fk(t, "job_id", "job_orders"),
        _fk(t, "candidate_id", "candidates"),
        _fk(t, "offer_id", "interview_offers"),
        _fk(t, "slot_id", "interview_slots"),
        _fk(t, "recruiter_user_id", "users"),
        _fk(t, "outcome_by_user_id", "users"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_status_start", t, ["agency_id", "status", "starts_at"])
    op.create_index(f"ix_{t}_agency_recruiter", t, ["agency_id", "recruiter_user_id", "starts_at"])
    op.create_index(f"ix_{t}_agency_candidate", t, ["agency_id", "candidate_id"])
    op.create_index(f"ix_{t}_agency_job", t, ["agency_id", "job_id"])
    op.create_index(
        f"uq_{t}_scheduled",
        t,
        ["agency_id", "submission_id"],
        unique=True,
        postgresql_where=sa.text("status = 'scheduled'"),
    )
    op.create_index(
        f"ix_{t}_scheduled_start",
        t,
        ["starts_at"],
        postgresql_where=sa.text("status = 'scheduled'"),
    )
    op.create_index(
        f"ix_{t}_unsynced",
        t,
        ["updated_at"],
        postgresql_where=sa.text(
            "calendar_synced_sequence IS NULL OR calendar_synced_sequence < sequence"
        ),
    )

    t = "interview_notices"
    op.create_table(
        t,
        *_tenant(t),
        sa.Column("interview_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("audience", sa.String(length=10), nullable=False),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("address", sa.String(length=320), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("detail", sa.String(length=500), nullable=True),
        sa.Column("outreach_message_id", sa.Uuid(), nullable=True),
        _time("sent_at"),
        *_timestamps(),
        _check(
            t,
            "interview_notice_kind",
            "kind",
            "'invite', 'update', 'cancel', 'reminder_24h', 'reminder_1h',"
            " 'alert_booked', 'alert_rescheduled', 'alert_cancelled'",
        ),
        _check(t, "interview_notice_audience", "audience", PARTIES),
        _check(t, "interview_notice_channel", "channel", CHANNELS),
        _check(
            t,
            "interview_notice_status",
            "status",
            "'queued', 'sent', 'failed', 'skipped', 'blocked'",
        ),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{t}_agency_id_id"),
        sa.UniqueConstraint("interview_id", "kind", "audience", "sequence", name=f"uq_{t}_once"),
        _fk(t, "interview_id", "interviews"),
        _fk(t, "outreach_message_id", "outreach_messages"),
    )
    op.create_index(f"ix_{t}_agency_id", t, ["agency_id"])
    op.create_index(f"ix_{t}_agency_interview", t, ["agency_id", "interview_id"])
    op.create_index(
        f"ix_{t}_queued", t, ["updated_at"], postgresql_where=sa.text("status = 'queued'")
    )

    for table in TABLES:
        enable_tenant_rls(table)

    create_lookup_function(
        *LINK_LOOKUP,
        returns="agency_id uuid, offer_id uuid",
        body="SELECT o.agency_id, o.id FROM interview_offers o WHERE o.token = p_token",
        app_role=app_role,
    )
    create_lookup_function(
        *DUE_LOOKUP,
        returns="agency_id uuid, interview_id uuid",
        body=DUE_BODY,
        app_role=app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*DUE_LOOKUP)
    drop_lookup_function(*LINK_LOOKUP)
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    for table in reversed(TABLES):
        op.drop_table(table)
    op.execute("UPDATE outreach_messages SET kind = 'outreach' WHERE kind = 'service'")
    _kind_check(OLD_KINDS)
