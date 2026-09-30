"""Hotlists through the API: a refresh ranks the open job orders for a bench consultant."""

from fastapi.testclient import TestClient

from tests.fakes import FakeEmbedder, FakeLLM
from tests.modules.preparation.helpers import add_consultant, java_requirement
from tests.support import API, Account, signup


def _on_bench(client: TestClient, owner: Account, candidate_id: str) -> None:
    response = client.patch(
        f"{API}/candidates/{candidate_id}",
        json={
            "is_bench": True,
            "bench_status": "marketing",
            "marketing_owner_user_id": owner.user_id,
        },
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text


def test_a_refresh_ranks_open_jobs_for_the_consultant(
    client: TestClient, llm: FakeLLM, embedder: FakeEmbedder
):
    owner = signup(client)
    job = java_requirement(client, owner)
    candidate_id = add_consultant(owner)
    _on_bench(client, owner, candidate_id)

    refresh = f"{API}/candidates/{candidate_id}/hotlist/refresh"
    response = client.post(refresh, headers=owner.headers)
    assert response.status_code == 202, response.text

    hotlist = client.get(f"{API}/candidates/{candidate_id}/hotlist", headers=owner.headers)
    assert hotlist.status_code == 200, hotlist.text
    body = hotlist.json()
    assert body["consultant"]["marketing_owner"]["id"] == owner.user_id
    assert body["run"]["status"] == "completed"
    assert [item["job"]["id"] for item in body["items"]] == [job["id"]]
    assert body["items"][0]["rank"] == 1

    overview = client.get(f"{API}/hotlists?owner=me", headers=owner.headers).json()
    assert [row["consultant"]["id"] for row in overview["items"]] == [candidate_id]
    assert [item["job"]["id"] for item in overview["items"][0]["top"]] == [job["id"]]

    item_id = body["items"][0]["id"]
    decided = client.patch(
        f"{API}/hotlist-items/{item_id}", json={"status": "shortlisted"}, headers=owner.headers
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "shortlisted"
