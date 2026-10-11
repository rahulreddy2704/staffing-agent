"""Test ATS tenant isolation (RLS)."""

import pytest
from sqlalchemy import select, text

from app.core.tenancy import tenant_session
from app.modules.ats.models import AtsConnection, ATSProvider


def test_ats_tables_have_rls(admin_db):
    """Test all ATS tables have RLS enabled."""
    tables = ["ats_connections", "ats_runs", "ats_external_links"]
    for table_name in tables:
        result = admin_db.execute(
            text(f"SELECT schemaname, tablename FROM pg_tables WHERE tablename = '{table_name}'")
        ).first()
        assert result is not None, f"{table_name} does not exist"

        # Verify RLS policy exists
        policies = admin_db.execute(
            text(f"SELECT COUNT(*) FROM pg_policies WHERE tablename = '{table_name}'")
        ).scalar()
        assert policies > 0, f"{table_name} has no RLS policies"
