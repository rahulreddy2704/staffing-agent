"""bench: consultant bench fields on candidates, and STEM OPT EAD as a work authorization

Revision ID: 0005
Revises: 0004
Create Date: 2026-09-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_AUTH = "'us_citizen', 'green_card', 'gc_ead', 'h1b', 'h4_ead', 'l2_ead', 'opt_ead', 'cpt', 'tn', 'other'"
NEW_AUTH = (
    "'us_citizen', 'green_card', 'gc_ead', 'h1b', 'h4_ead', 'l2_ead', 'opt_ead', 'stem_opt_ead',"
    " 'cpt', 'tn', 'other'"
)
BENCH_STATUSES = "'on_bench', 'marketing', 'submitted', 'interviewing', 'placed', 'paused'"


def _work_auth_checks(values: str) -> None:
    op.drop_constraint("ck_candidates_work_authorization", "candidates", type_="check")
    op.create_check_constraint(
        "ck_candidates_work_authorization", "candidates", f"work_authorization IN ({values})"
    )
    op.drop_constraint("ck_job_orders_work_auth_values", "job_orders", type_="check")
    op.create_check_constraint(
        "ck_job_orders_work_auth_values", "job_orders", f"work_auth_allowed <@ ARRAY[{values}]::text[]"
    )


def upgrade() -> None:
    _work_auth_checks(NEW_AUTH)

    op.add_column("candidates", sa.Column("is_bench", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("candidates", sa.Column("bench_status", sa.String(length=20), nullable=True))
    op.add_column("candidates", sa.Column("bench_since", sa.Date(), nullable=True))
    op.add_column("candidates", sa.Column("visa_expiry", sa.Date(), nullable=True))
    op.add_column("candidates", sa.Column("target_rate_min", sa.Numeric(10, 2), nullable=True))
    op.add_column("candidates", sa.Column("target_rate_max", sa.Numeric(10, 2), nullable=True))
    op.add_column("candidates", sa.Column("target_rate_unit", sa.String(length=10), nullable=True))
    op.add_column(
        "candidates",
        sa.Column("tax_terms_ok", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    )
    op.add_column("candidates", sa.Column("relocation_ok", sa.Boolean(), nullable=True))
    op.add_column(
        "candidates",
        sa.Column("preferred_locations", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
    )
    op.add_column("candidates", sa.Column("remote_only", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("candidates", sa.Column("marketing_owner_user_id", sa.Uuid(), nullable=True))

    op.create_check_constraint("ck_candidates_bench_status", "candidates", f"bench_status IN ({BENCH_STATUSES})")
    op.create_check_constraint("ck_candidates_target_rate_unit", "candidates", "target_rate_unit IN ('hour', 'year')")
    op.create_check_constraint("ck_candidates_bench_has_status", "candidates", "is_bench = (bench_status IS NOT NULL)")
    op.create_check_constraint("ck_candidates_bench_has_since", "candidates", "is_bench = (bench_since IS NOT NULL)")
    op.create_check_constraint(
        "ck_candidates_target_rate_not_negative",
        "candidates",
        "coalesce(target_rate_min, 0) >= 0 AND coalesce(target_rate_max, 0) >= 0",
    )
    op.create_check_constraint(
        "ck_candidates_target_rate_ordered",
        "candidates",
        "target_rate_min IS NULL OR target_rate_max IS NULL OR target_rate_min <= target_rate_max",
    )
    op.create_check_constraint(
        "ck_candidates_target_rate_has_unit",
        "candidates",
        "(target_rate_unit IS NULL) = (target_rate_min IS NULL AND target_rate_max IS NULL)",
    )
    op.create_check_constraint(
        "ck_candidates_tax_terms_values", "candidates", "tax_terms_ok <@ ARRAY['c2c', 'w2', '1099']::text[]"
    )
    op.create_foreign_key(
        "fk_candidates_marketing_owner_user_id_same_agency",
        "candidates",
        "users",
        ["agency_id", "marketing_owner_user_id"],
        ["agency_id", "id"],
    )
    op.create_index("ix_candidates_agency_bench", "candidates", ["agency_id", "is_bench", "bench_status"])
    op.create_index("ix_candidates_agency_marketing_owner", "candidates", ["agency_id", "marketing_owner_user_id"])


def downgrade() -> None:
    op.drop_index("ix_candidates_agency_marketing_owner", table_name="candidates")
    op.drop_index("ix_candidates_agency_bench", table_name="candidates")
    op.drop_constraint("fk_candidates_marketing_owner_user_id_same_agency", "candidates", type_="foreignkey")
    for name in (
        "ck_candidates_tax_terms_values",
        "ck_candidates_target_rate_has_unit",
        "ck_candidates_target_rate_ordered",
        "ck_candidates_target_rate_not_negative",
        "ck_candidates_bench_has_since",
        "ck_candidates_bench_has_status",
        "ck_candidates_target_rate_unit",
        "ck_candidates_bench_status",
    ):
        op.drop_constraint(name, "candidates", type_="check")
    for column in (
        "marketing_owner_user_id",
        "remote_only",
        "preferred_locations",
        "relocation_ok",
        "tax_terms_ok",
        "target_rate_unit",
        "target_rate_max",
        "target_rate_min",
        "visa_expiry",
        "bench_since",
        "bench_status",
        "is_bench",
    ):
        op.drop_column("candidates", column)
    # Rows using the new value would violate the old constraints.
    op.execute("UPDATE candidates SET work_authorization = 'opt_ead' WHERE work_authorization = 'stem_opt_ead'")
    op.execute(
        "UPDATE job_orders SET work_auth_allowed = array_replace(work_auth_allowed, 'stem_opt_ead', 'opt_ead')"
    )
    _work_auth_checks(OLD_AUTH)
