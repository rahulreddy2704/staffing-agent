"""candidates: candidates, resumes, imports, embeddings (pgvector) and search helpers

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from migrations.rls import disable_tenant_rls, enable_tenant_rls

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("candidates", "candidate_imports", "candidate_resumes", "candidate_embeddings")
WORK_AUTHORIZATIONS = (
    "('us_citizen', 'green_card', 'gc_ead', 'h1b', 'h4_ead', 'l2_ead', 'opt_ead', 'cpt', 'tn',"
    " 'other')"
)
SEARCH_VECTOR = (
    "setweight(to_tsvector('simple', coalesce(full_name, '')), 'A')"
    " || setweight(to_tsvector('english', coalesce(title, '')), 'A')"
    " || setweight(to_tsvector('english', sp_array_text(skills)), 'B')"
    " || setweight(to_tsvector('simple', coalesce(city, '') || ' ' || coalesce(state, '')), 'C')"
    " || setweight(to_tsvector('english', coalesce(summary, '')), 'D')"
)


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


def _counter(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), server_default=sa.text("0"), nullable=False)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # Generated columns need IMMUTABLE functions; array_to_string() and array casts are STABLE
    # only because of other element types. For text[] they are immutable.
    op.execute(
        "CREATE FUNCTION sp_array_text(text[]) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE"
        " AS $$ SELECT coalesce(array_to_string($1, ' '), '') $$"
    )
    op.execute(
        "CREATE FUNCTION sp_lower_array(text[]) RETURNS text[] LANGUAGE sql IMMUTABLE PARALLEL SAFE"
        " AS $$ SELECT coalesce(array_agg(lower(s) ORDER BY i), '{}')"
        " FROM unnest($1) WITH ORDINALITY AS t(s, i) $$"
    )

    op.create_table(
        "candidates",
        *_tenant("candidates"),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("name_key", sa.String(length=200), nullable=False),
        _text_array("emails"),
        _text_array("phones"),
        sa.Column("linkedin_url", sa.String(length=300), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("state", sa.String(length=100), nullable=True),
        sa.Column("country", sa.String(length=100), nullable=True),
        sa.Column("work_authorization", sa.String(length=20), nullable=True),
        _text_array("skills"),
        sa.Column("skill_keys", postgresql.ARRAY(sa.Text()), sa.Computed("sp_lower_array(skills)", persisted=True), nullable=True),
        sa.Column("years_experience", sa.Numeric(4, 1), nullable=True),
        sa.Column("rate_expectation", sa.Numeric(10, 2), nullable=True),
        sa.Column("rate_unit", sa.String(length=10), nullable=True),
        sa.Column("availability", sa.String(length=200), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("source_detail", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("sms_opt_in", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("email_opt_out", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last_contacted_at", sa.DateTime(timezone=True), nullable=True),
        _text_array("edited_fields"),
        sa.Column("search_vector", postgresql.TSVECTOR(), sa.Computed(SEARCH_VECTOR, persisted=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(f"work_authorization IN {WORK_AUTHORIZATIONS}", name="ck_candidates_work_authorization"),
        sa.CheckConstraint("rate_unit IN ('hour', 'year')", name="ck_candidates_rate_unit"),
        sa.CheckConstraint("source IN ('resume_upload', 'csv_import')", name="ck_candidates_candidate_source"),
        sa.CheckConstraint(
            "status IN ('active', 'placed', 'inactive', 'do_not_use')", name="ck_candidates_candidate_status"
        ),
        sa.CheckConstraint("rate_expectation IS NULL OR rate_expectation >= 0", name="ck_candidates_rate_positive"),
        sa.CheckConstraint("(rate_expectation IS NULL) = (rate_unit IS NULL)", name="ck_candidates_rate_has_unit"),
        sa.UniqueConstraint("agency_id", "id", name="uq_candidates_agency_id_id"),
    )
    op.create_index("ix_candidates_agency_id", "candidates", ["agency_id"])
    op.create_index("ix_candidates_emails", "candidates", ["emails"], postgresql_using="gin")
    op.create_index("ix_candidates_phones", "candidates", ["phones"], postgresql_using="gin")
    op.create_index("ix_candidates_skill_keys", "candidates", ["skill_keys"], postgresql_using="gin")
    op.create_index("ix_candidates_search_vector", "candidates", ["search_vector"], postgresql_using="gin")
    op.create_index(
        "ix_candidates_agency_name_key",
        "candidates",
        ["agency_id", "name_key"],
        postgresql_ops={"name_key": "varchar_pattern_ops"},
    )
    op.create_index("ix_candidates_agency_linkedin", "candidates", ["agency_id", "linkedin_url"])
    op.create_index("ix_candidates_agency_updated", "candidates", ["agency_id", "updated_at"])
    op.create_index("ix_candidates_agency_contacted", "candidates", ["agency_id", "last_contacted_at"])

    op.create_table(
        "candidate_imports",
        *_tenant("candidate_imports"),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("file_key", sa.String(length=300), nullable=True),
        sa.Column("preview", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("column_mapping", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        _counter("total_rows"),
        _counter("created_count"),
        _counter("merged_count"),
        _counter("skipped_count"),
        _counter("failed_count"),
        sa.Column("row_errors", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("kind IN ('resumes', 'csv')", name="ck_candidate_imports_import_kind"),
        sa.CheckConstraint(
            "status IN ('pending_mapping', 'queued', 'processing', 'completed', 'failed')",
            name="ck_candidate_imports_import_status",
        ),
        _same_agency_fk("candidate_imports", "created_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name="uq_candidate_imports_agency_id_id"),
    )
    op.create_index("ix_candidate_imports_agency_id", "candidate_imports", ["agency_id"])
    op.create_index("ix_candidate_imports_agency_created", "candidate_imports", ["agency_id", "created_at"])

    op.create_table(
        "candidate_resumes",
        *_tenant("candidate_resumes"),
        sa.Column("candidate_id", sa.Uuid(), nullable=True),
        sa.Column("import_id", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("file_key", sa.String(length=300), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="queued", nullable=False),
        sa.Column("match_reason", sa.String(length=30), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        _counter("attempts"),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.Column("parsed_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("prompt_id", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("parsed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', coalesce(raw_text, ''))", persisted=True),
            nullable=True,
        ),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('queued', 'parsed', 'failed', 'duplicate')", name="ck_candidate_resumes_resume_status"
        ),
        sa.CheckConstraint(
            "match_reason IN ('email', 'phone', 'linkedin', 'name', 'uploaded_to_candidate')",
            name="ck_candidate_resumes_match_reason",
        ),
        sa.CheckConstraint("status <> 'parsed' OR version IS NOT NULL", name="ck_candidate_resumes_parsed_has_version"),
        sa.CheckConstraint(
            "version IS NULL OR candidate_id IS NOT NULL", name="ck_candidate_resumes_version_has_candidate"
        ),
        _same_agency_fk("candidate_resumes", "candidate_id", "candidates"),
        _same_agency_fk("candidate_resumes", "import_id", "candidate_imports"),
        _same_agency_fk("candidate_resumes", "uploaded_by_user_id", "users"),
        sa.UniqueConstraint("agency_id", "id", name="uq_candidate_resumes_agency_id_id"),
        sa.UniqueConstraint("candidate_id", "version", name="uq_candidate_resumes_version"),
    )
    op.create_index("ix_candidate_resumes_agency_id", "candidate_resumes", ["agency_id"])
    op.create_index("ix_candidate_resumes_agency_candidate", "candidate_resumes", ["agency_id", "candidate_id"])
    op.create_index("ix_candidate_resumes_agency_import", "candidate_resumes", ["agency_id", "import_id"])
    op.create_index("ix_candidate_resumes_agency_sha256", "candidate_resumes", ["agency_id", "file_sha256"])
    op.create_index(
        "ix_candidate_resumes_agency_status", "candidate_resumes", ["agency_id", "status", "created_at"]
    )
    op.create_index(
        "ix_candidate_resumes_search_vector", "candidate_resumes", ["search_vector"], postgresql_using="gin"
    )

    op.create_table(
        "candidate_embeddings",
        *_tenant("candidate_embeddings"),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        # No ANN index yet: C3 picks the index strategy (see docs/decisions/002-tenancy.md).
        sa.Column("embedding", Vector(1024), nullable=False),
        *_timestamps(),
        _same_agency_fk("candidate_embeddings", "candidate_id", "candidates"),
        sa.UniqueConstraint("candidate_id", name="uq_candidate_embeddings_candidate_id"),
    )
    op.create_index("ix_candidate_embeddings_agency_id", "candidate_embeddings", ["agency_id"])

    for table in TABLES:
        enable_tenant_rls(table)


def downgrade() -> None:
    for table in reversed(TABLES):
        disable_tenant_rls(table)
    op.drop_table("candidate_embeddings")
    op.drop_table("candidate_resumes")
    op.drop_table("candidate_imports")
    op.drop_table("candidates")
    op.execute("DROP FUNCTION IF EXISTS sp_lower_array(text[])")
    op.execute("DROP FUNCTION IF EXISTS sp_array_text(text[])")
    # The vector extension stays: other database objects may use it, and it's harmless.
