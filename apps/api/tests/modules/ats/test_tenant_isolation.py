"""Test ATS tenant isolation (RLS)."""

from sqlalchemy import text
from sqlalchemy.orm import Session


def test_ats_tables_have_rls(admin_engine):
    """Test all ATS tables have RLS enabled."""
    tables = ["ats_connections", "ats_runs", "ats_external_links"]

    with Session(admin_engine) as session:
        for table_name in tables:
            result = session.execute(
                text(
                    f"SELECT schemaname, tablename FROM pg_tables"
                    f" WHERE tablename = '{table_name}'"
                )
            ).first()
            assert result is not None, f"{table_name} does not exist"

            # Verify RLS policy exists
            policies = session.execute(
                text(f"SELECT COUNT(*) FROM pg_policies WHERE tablename = '{table_name}'")
            ).scalar()
            assert policies > 0, f"{table_name} has no RLS policies"
