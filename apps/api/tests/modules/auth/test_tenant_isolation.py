"""Done-when: a user from Agency A can never read Agency B's data, through any endpoint."""

import uuid

import pytest
from sqlalchemy import text

from app.core.security import create_access_token
from tests.support import API, Account, create_invite, invite_and_accept, signup


@pytest.fixture
def world(client) -> tuple[Account, Account, Account, dict]:
    a = signup(client, agency_name="Agency A", name="Alice A")
    b = signup(client, agency_name="Agency B", name="Bob B")
    b_recruiter = invite_and_accept(client, b, name="Bea Recruiter")
    b_pending = create_invite(client, b)
    return a, b, b_recruiter, b_pending


def test_team_lists_only_show_the_callers_agency(client, world):
    a, *_ = world
    users = client.get(f"{API}/users", headers=a.headers).json()["items"]
    assert [u["id"] for u in users] == [a.user_id]
    assert client.get(f"{API}/invites", headers=a.headers).json()["items"] == []
    activities = client.get(f"{API}/activities?limit=100", headers=a.headers).json()["items"]
    assert activities
    assert all(item["actor"] is None or item["actor"]["id"] == a.user_id for item in activities)


def test_cannot_act_on_another_agencys_invite(client, world):
    a, b, _, b_pending = world
    response = client.post(f"{API}/invites/{b_pending['id']}/revoke", headers=a.headers)
    assert response.status_code == 404
    b_invites = client.get(f"{API}/invites", headers=b.headers).json()["items"]
    assert next(i for i in b_invites if i["id"] == b_pending["id"])["status"] == "pending"


def test_filtering_activities_by_another_agencys_entity_finds_nothing(client, world):
    a, _, b_recruiter, b_pending = world
    for entity_id in (b_recruiter.user_id, b_pending["id"]):
        response = client.get(f"{API}/activities?entity_id={entity_id}", headers=a.headers)
        assert response.json()["items"] == []


def test_a_token_claiming_another_agency_is_rejected(client, world):
    a, b, *_ = world
    # Correctly signed, but A's user doesn't exist inside agency B.
    forged, _ = create_access_token(uuid.UUID(a.user_id), uuid.UUID(b.agency_id))
    headers = {"Authorization": f"Bearer {forged}"}
    for path in ("/auth/me", "/users", "/activities"):
        assert client.get(f"{API}{path}", headers=headers).status_code == 401


def test_no_response_contains_another_agencys_ids(client, admin_engine, world):
    a, b, *_ = world
    with admin_engine.connect() as conn:
        b_ids = {b.agency_id}
        for table in ("users", "invites", "activities"):
            rows = conn.execute(
                text(f"SELECT id FROM {table} WHERE agency_id = :b"), {"b": b.agency_id}
            )
            b_ids |= {str(row.id) for row in rows}
    assert len(b_ids) > 5

    for path in ("/auth/me", "/users", "/invites", "/activities?limit=100"):
        response = client.get(f"{API}{path}", headers=a.headers)
        assert response.status_code == 200, path
        leaked = [i for i in b_ids if i in response.text]
        assert leaked == [], f"{path} leaked {leaked}"
