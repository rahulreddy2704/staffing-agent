"""submittals: packs, a pending_approval status, and the time-to-submit clock (C6)

Revision ID: 0016
Revises: 0015
Create Date: 2026-10-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.rls import disable_tenant_rls, enable_tenant_rls

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = "'ready', 'applied', 'vendor_ack', 'interview', 'rejected', 'placed', 'withdrawn'"
NEW_STATUSES = OLD_STATUSES + ", 'pending_approval'"
OLD_KINDS = "'tailored', 'base'"
NEW_KINDS = OLD_KINDS + ", 'submittal'"
T = "submittal_packs"


def _checks(statuses: str, kinds: str) -> None:
    op.drop_constraint("ck_submissions_submission_status", "submissions", type_="check")
    op.create_check_constraint(
        "ck_submissions_submission_status", "submissions", f"status IN ({statuses})"
    )
    op.drop_constraint(
        "ck_submission_emails_submission_resume_kind", "submission_emails", type_="check"
    )
    op.create_check_constraint(
        "ck_submission_emails_submission_resume_kind",
        "submission_emails",
        f"resume_kind IN ({kinds})",
    )


def _fk(column: str, target: str) -> sa.ForeignKeyConstraint:
    # Postgres FK checks ignore RLS; the composite key keeps references inside one agency.
    return sa.ForeignKeyConstraint(
        ["agency_id", column],
        [f"{target}.agency_id", f"{target}.id"],
        name=f"fk_{T}_{column}_same_agency",
    )


def _time(name: str, nullable: bool = True, default: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.text("now()") if default else None,
        nullable=nullable,
    )


def upgrade() -> None:
    _checks(NEW_STATUSES, NEW_KINDS)
    op.add_column("submissions", sa.Column("duplicate_window_days", sa.Integer(), nullable=True))
    op.add_column("submissions", sa.Column("time_to_submit_seconds", sa.Integer(), nullable=True))

    op.create_table(
        T,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agency_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("resume_content", postgresql.JSONB(), nullable=False),
        sa.Column("resume_source", sa.String(length=20), nullable=False),
        sa.Column("writeup", postgresql.JSONB(), nullable=False),
        sa.Column(
            "blocked", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("mode", sa.String(length=10), nullable=False),
        sa.Column("warning", sa.String(length=300), nullable=True),
        sa.Column("prompt_id", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("generation_ms", sa.Integer(), nullable=False),
        _time("generated_at", nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        _time("edited_at"),
        sa.Column("edited_by_user_id", sa.Uuid(), nullable=True),
        _time("approved_at"),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("delivery", sa.String(length=10), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        _time("created_at", nullable=False, default=True),
        _time("updated_at", nullable=False, default=True),
        sa.CheckConstraint("mode IN ('ai', 'rules')", name=f"ck_{T}_submittal_writeup_mode"),
        sa.CheckConstraint("delivery IN ('email', 'download')", name=f"ck_{T}_submittal_delivery"),
        sa.CheckConstraint(
            "(approved_at IS NULL) = (approved_by_user_id IS NULL)",
            name=f"ck_{T}_approved_has_user",
        ),
        sa.CheckConstraint(
            "(approved_at IS NULL) = (delivery IS NULL)", name=f"ck_{T}_approved_has_delivery"
        ),
        sa.CheckConstraint("generation_ms >= 0", name=f"ck_{T}_generation_ms_not_negative"),
        sa.ForeignKeyConstraint(
            ["agency_id"], ["agencies.id"], name=f"fk_{T}_agency_id_agencies", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=f"pk_{T}"),
        sa.UniqueConstraint("agency_id", "id", name=f"uq_{T}_agency_id_id"),
        sa.UniqueConstraint("submission_id", name=f"uq_{T}_submission"),
        _fk("submission_id", "submissions"),
        _fk("created_by_user_id", "users"),
        _fk("edited_by_user_id", "users"),
        _fk("approved_by_user_id", "users"),
    )
    op.create_index(f"ix_{T}_agency_id", T, ["agency_id"])
    enable_tenant_rls(T)


def downgrade() -> None:
    disable_tenant_rls(T)
    op.drop_table(T)
    op.drop_column("submissions", "time_to_submit_seconds")
    op.drop_column("submissions", "duplicate_window_days")
    # A submittal waiting for approval never went out: it goes back to ready.
    op.execute("UPDATE submissions SET status = 'ready' WHERE status = 'pending_approval'")
    op.execute("UPDATE submission_emails SET resume_kind = 'base' WHERE resume_kind = 'submittal'")
    _checks(OLD_STATUSES, OLD_KINDS)
