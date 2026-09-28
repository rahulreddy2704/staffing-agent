"""Agency A can never see or change Agency B's job orders."""

from uuid import UUID

import pytest
from sqlalchemy import text

from app.core.tenancy import cross_tenant_lookup, tenant_session
from tests.modules.jobs.helpers import answer_with, job_text, parsed_job, paste
from tests.support import API, signup


@pytest.fixture
def world(client, llm):
    a = signup(client, agency_name="Agency A")
    b = signup(client, agency_name="Agency B")
    job = parsed_job()
    answer_with(llm, job)
    b_job = paste(client, b, job_text(job))
    return a, b, b_job["id"]


def test_another_agencys_job_is_404_everywhere(client, world):
    a, _, job_id = world
    for method, path, body in [
        ("GET", f"/jobs/{job_id}", None),
        ("PATCH", f"/jobs/{job_id}", {"title": "hijacked"}),
        ("POST", f"/jobs/{job_id}/activate", None),
        ("POST", f"/jobs/{job_id}/reparse", None),
        ("GET", f"/jobs/{job_id}/activity", None),
    ]:
        response = client.request(method, f"{API}{path}", json=body, headers=a.headers)
        assert response.status_code == 404, (method, path, response.status_code)


def test_lists_only_show_the_callers_agency(client, world):
    a, *_ = world
    assert client.get(f"{API}/jobs", headers=a.headers).json() == {"items": [], "total": 0}
    assert client.get(f"{API}/jobs", params={"q": "java"}, headers=a.headers).json()["total"] == 0


def test_raw_sql_on_job_tables_sees_one_agency(world):
    a, *_ = world
    with tenant_session(UUID(a.agency_id)) as db:
        for table in ("job_orders", "clients", "job_intake_emails"):
            assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table


def test_the_inbound_lookup_returns_only_the_agency_id(client, world):
    _, b, _ = world
    address = client.get(f"{API}/intake-address", headers=b.headers).json()["address"]
    token = address.split("+")[1].split("@")[0]
    row = cross_tenant_lookup("lookup_inbound_address", token)
    assert row._fields == ("agency_id",)
    assert str(row.agency_id) == b.agency_id
    assert cross_tenant_lookup("lookup_inbound_address", "0" * 32) is None
