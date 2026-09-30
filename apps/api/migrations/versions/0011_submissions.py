"""submissions: applying bench consultants, vendor emails, recruiter mailboxes, extension tokens (BS5)

Revision ID: 0011
Revises: 0010
Create Date: 2026-09-29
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

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("submissions", "submission_emails", "user_mailboxes", "extension_tokens")
TOKEN_LOOKUP = ("lookup_extension_token", [("p_token_hash", "text")])
STATUSES = "'ready', 'applied', 'vendor_ack', 'interview', 'rejected', 'placed', 'withdrawn'"
SENT = "'applied', 'interview', 'placed', 'rejected', 'vendor_ack'"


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
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{table}_agency_id_id"),
    ]


def _same_agency_fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    # Postgres FK checks ignore RLS; the composite key keeps references inside one agency.
    return sa.ForeignKeyConstraint(
        ["agency_id", column], [f"{target}.agency_id", f"{target}.id"], name=f"fk_{table}_{column}_same_agency"
    )


def upgrade() -> None:
    op.create_table(
        "submissions",
        *_tenant("submissions"),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=True),
        sa.Column("tailored_resume_id", sa.Uuid(), nullable=True),
        sa.Column("end_client", sa.String(length=200), nullable=True),
        sa.Column("end_client_key", sa.String(length=200), nullable=True),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("posting_url", sa.String(length=2000), nullable=True),
        sa.Column("vendor_contact_email", sa.String(length=320), nullable=True),
        sa.Column("rate_submitted", sa.Numeric(10, 2), nullable=True),
        sa.Column("rate_unit", sa.String(length=10), nullable=True),
        sa.Column("rtr_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rtr_confirmed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="ready", nullable=False),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("applied_via", sa.String(length=20), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("method IN ('email', 'portal', 'easy_apply', 'unknown')", name="ck_submissions_submission_method"),
        sa.CheckConstraint("rate_unit IN ('hour', 'year')", name="ck_submissions_submission_rate_unit"),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="ck_submissions_submission_status"),
        sa.CheckConstraint("applied_via IN ('portal', 'email', 'extension')", name="ck_submissions_submission_applied_via"),
        sa.CheckConstraint("coalesce(rate_submitted, 0) >= 0", name="ck_submissions_rate_not_negative"),
        sa.CheckConstraint("(rate_submitted IS NULL) = (rate_unit IS NULL)", name="ck_submissions_rate_has_unit"),
        sa.CheckConstraint(f"status NOT IN ({SENT}) OR applied_at IS NOT NULL", name="ck_submissions_sent_has_applied_at"),
        sa.CheckConstraint("(applied_at IS NULL) = (applied_via IS NULL)", name="ck_submissions_applied_has_via"),
        sa.CheckConstraint("(applied_at IS NULL) = (applied_by_user_id IS NULL)", name="ck_submissions_applied_has_user"),
        sa.CheckConstraint(
            "(rtr_confirmed_at IS NULL) = (rtr_confirmed_by_user_id IS NULL)", name="ck_submissions_rtr_has_user"
        ),
        _same_agency_fk("submissions", "candidate_id", "candidates"),
        _same_agency_fk("submissions", "job_id", "job_orders"),
        _same_agency_fk("submissions", "vendor_id", "vendors"),
        _same_agency_fk("submissions", "applied_by_user_id", "users"),
        _same_agency_fk("submissions", "created_by_user_id", "users"),
        _same_agency_fk("submissions", "rtr_confirmed_by_user_id", "users"),
    )
    op.create_index("ix_submissions_agency_id", "submissions", ["agency_id"])
    op.create_index(
        "uq_submissions_candidate_job_live",
        "submissions",
        ["agency_id", "candidate_id", "job_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'withdrawn'"),
    )
    op.create_index("ix_submissions_agency_job", "submissions", ["agency_id", "job_id"])
    op.create_index("ix_submissions_agency_vendor", "submissions", ["agency_id", "vendor_id"])
    op.create_index(
        "ix_submissions_agency_candidate_end_client", "submissions", ["agency_id", "candidate_id", "end_client_key"]
    )
    op.create_index(
        "ix_submissions_agency_status_changed", "submissions", ["agency_id", "status", "status_changed_at"]
    )
    op.create_index("ix_submissions_agency_applied", "submissions", ["agency_id", "applied_at"])

    op.create_table(
        "submission_emails",
        *_tenant("submission_emails"),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("sender_user_id", sa.Uuid(), nullable=False),
        sa.Column("to_email", sa.String(length=320), nullable=False),
        sa.Column("cc_email", sa.String(length=320), nullable=True),
        sa.Column("subject", sa.String(length=300), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("resume_kind", sa.String(length=10), nullable=True),
        sa.Column("attachment_name", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=10), server_default="queued", nullable=False),
        sa.Column("message_id", sa.String(length=300), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error", sa.String(length=1000), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("resume_kind IN ('tailored', 'base')", name="ck_submission_emails_submission_resume_kind"),
        sa.CheckConstraint("status IN ('queued', 'sent', 'failed')", name="ck_submission_emails_submission_email_status"),
        sa.CheckConstraint("(status = 'sent') = (sent_at IS NOT NULL)", name="ck_submission_emails_sent_has_time"),
        sa.CheckConstraint("attempts >= 0", name="ck_submission_emails_attempts_not_negative"),
        sa.UniqueConstraint("message_id", name="uq_submission_emails_message_id"),
        _same_agency_fk("submission_emails", "submission_id", "submissions"),
        _same_agency_fk("submission_emails", "sender_user_id", "users"),
    )
    op.create_index("ix_submission_emails_agency_id", "submission_emails", ["agency_id"])
    op.create_index(
        "ix_submission_emails_agency_submission", "submission_emails", ["agency_id", "submission_id"]
    )

    op.create_table(
        "user_mailboxes",
        *_tenant("user_mailboxes"),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("from_name", sa.String(length=200), nullable=True),
        sa.Column("from_email", sa.String(length=320), nullable=False),
        sa.Column("smtp_host", sa.String(length=253), nullable=False),
        sa.Column("smtp_port", sa.Integer(), nullable=False),
        sa.Column("security", sa.String(length=10), nullable=False),
        sa.Column("username", sa.String(length=320), nullable=False),
        sa.Column("secret_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=1000), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("security IN ('ssl', 'starttls')", name="ck_user_mailboxes_mailbox_security"),
        sa.CheckConstraint("smtp_port BETWEEN 1 AND 65535", name="ck_user_mailboxes_port_range"),
        sa.UniqueConstraint("agency_id", "user_id", name="uq_user_mailboxes_user"),
        _same_agency_fk("user_mailboxes", "user_id", "users"),
    )
    op.create_index("ix_user_mailboxes_agency_id", "user_mailboxes", ["agency_id"])

    op.create_table(
        "extension_tokens",
        *_tenant("extension_tokens"),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("token_prefix", sa.String(length=12), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("token_hash", name="uq_extension_tokens_token_hash"),
        _same_agency_fk("extension_tokens", "user_id", "users"),
    )
    op.create_index("ix_extension_tokens_agency_id", "extension_tokens", ["agency_id"])
    op.create_index("ix_extension_tokens_agency_user", "extension_tokens", ["agency_id", "user_id"])

    for table in TABLES:
        enable_tenant_rls(table)

    # The extension's requests carry a token, not a session: find the token's agency and user
    # here (a live token only), then switch to that agency's session.
    create_lookup_function(
        *TOKEN_LOOKUP,
        returns="agency_id uuid, user_id uuid, token_id uuid",
        body=(
            "SELECT t.agency_id, t.user_id, t.id FROM extension_tokens t"
            " WHERE t.token_hash = p_token_hash AND t.revoked_at IS NULL AND t.expires_at > now()"
        ),
        app_role=get_settings().db_app_role,
    )


def downgrade() -> None:
    drop_lookup_function(*TOKEN_LOOKUP)
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    op.drop_table("extension_tokens")
    op.drop_table("user_mailboxes")
    op.drop_table("submission_emails")
    op.drop_table("submissions")
