"""Agency A can never see or touch Agency B's candidates, resumes or imports."""

from uuid import UUID

import pytest
from sqlalchemy import text

from app.core.tenancy import tenant_session
from tests.modules.candidates.helpers import (
    list_candidates,
    parsed_resume,
    upload_csv,
    upload_people,
)
from tests.support import API, signup


@pytest.fixture
def world(client, llm):
    a = signup(client, agency_name="Agency A")
    b = signup(client, agency_name="Agency B")
    b_upload = upload_people(client, b, llm, parsed_resume("Jane Doe"))
    b_candidate = list_candidates(client, b)["items"][0]["id"]
    b_csv = upload_csv(client, b, "Name,Email\nLuis Ortega,luis@example.com\n").json()
    return a, b, b_candidate, b_upload["resumes"][0]["id"], b_csv["id"]


def test_another_agencys_records_are_404_everywhere(client, world):
    a, _, candidate_id, resume_id, import_id = world
    for method, path, body in [
        ("GET", f"/candidates/{candidate_id}", None),
        ("PATCH", f"/candidates/{candidate_id}", {"title": "hijacked"}),
        ("GET", f"/candidates/{candidate_id}/activity", None),
        ("GET", f"/resumes/{resume_id}", None),
        ("GET", f"/resumes/{resume_id}/file", None),
        ("POST", f"/resumes/{resume_id}/retry", None),
        ("GET", f"/candidate-imports/{import_id}", None),
        ("POST", f"/candidate-imports/{import_id}/start", {"mapping": {"Name": "full_name"}}),
    ]:
        response = client.request(method, f"{API}{path}", json=body, headers=a.headers)
        assert response.status_code == 404, (method, path, response.status_code)


def test_lists_and_search_only_show_the_callers_agency(client, world):
    a, *_ = world
    assert list_candidates(client, a)["total"] == 0
    assert list_candidates(client, a, q="jane")["total"] == 0
    assert client.get(f"{API}/candidate-imports", headers=a.headers).json()["items"] == []
    assert client.get(f"{API}/resumes", headers=a.headers).json()["items"] == []


def test_uploading_to_another_agencys_candidate_is_refused(client, world):
    a, _, candidate_id, *_ = world
    response = client.post(
        f"{API}/candidates/{candidate_id}/resumes",
        files=[("file", ("x.pdf", b"%PDF-1.4 x", "application/pdf"))],
        headers=a.headers,
    )
    assert response.status_code == 404


def test_the_same_person_in_two_agencies_is_two_candidates(client, world, llm):
    """Duplicate detection never looks across agencies."""
    a, b, b_candidate, *_ = world
    upload_people(client, a, llm, parsed_resume("Jane Doe"))
    a_candidates = list_candidates(client, a)["items"]
    assert len(a_candidates) == 1 and a_candidates[0]["id"] != b_candidate
    detail = client.get(f"{API}/candidates/{b_candidate}", headers=b.headers).json()
    assert len(detail["resumes"]) == 1


def test_an_identical_file_in_another_agency_is_parsed_again(client, world, llm):
    """The duplicate-file shortcut is per agency too."""
    a, *_ = world
    calls = len(llm.calls)
    upload_people(client, a, llm, parsed_resume("Jane Doe"))
    assert len(llm.calls) == calls + 1


def test_raw_sql_on_candidate_tables_sees_one_agency(client, world, admin_engine):
    a, *_ = world
    with tenant_session(UUID(a.agency_id)) as db:
        for table in (
            "candidates",
            "candidate_resumes",
            "candidate_imports",
            "candidate_embeddings",
        ):
            count = db.execute(text(f"SELECT count(*) FROM {table}")).scalar()
            assert count == 0, table
    with admin_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM candidate_embeddings")).scalar() == 1
