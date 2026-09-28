"""Agency A can never see, rank or change Agency B's matches."""

from uuid import UUID

import pytest
from sqlalchemy import text

from app.core.tenancy import tenant_session
from tests.modules.matching.helpers import active_job, add_candidate, matches
from tests.support import API, signup

JAVA = ["Java", "Spring Boot", "PostgreSQL"]


@pytest.fixture
def world(client):
    a = signup(client, agency_name="Agency A")
    b = signup(client, agency_name="Agency B")
    add_candidate(b, "Bea Other", skills=JAVA)
    b_job = active_job(client, b)
    [b_match] = matches(client, b, b_job["id"])["items"]
    return a, b, b_job["id"], b_match["id"]


def test_another_agencys_matches_are_404_everywhere(client, world):
    a, _, job_id, match_id = world
    for method, path, body in [
        ("GET", f"/jobs/{job_id}/matches", None),
        ("POST", f"/jobs/{job_id}/matches/run", None),
        ("PATCH", f"/matches/{match_id}", {"status": "shortlisted"}),
        ("POST", f"/matches/{match_id}/contacted", {"channel": "phone"}),
    ]:
        response = client.request(method, f"{API}{path}", json=body, headers=a.headers)
        assert response.status_code == 404, (method, path, response.status_code)


def test_a_run_only_ranks_the_agencys_own_candidates(client, world):
    a, *_ = world
    mine = add_candidate(a, "Abe Mine", skills=["Java"])
    job = active_job(client, a)
    listing = matches(client, a, job["id"])
    assert [item["candidate"]["id"] for item in listing["items"]] == [mine]
    assert listing["run"]["candidates_total"] == 1


def test_raw_sql_on_matching_tables_sees_one_agency(world):
    a, *_ = world
    with tenant_session(UUID(a.agency_id)) as db:
        for table in ("matches", "match_runs", "job_embeddings"):
            assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
