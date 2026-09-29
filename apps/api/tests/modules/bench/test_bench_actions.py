"""Bulk bench actions, the per-agency Bench Sales switch, and agency isolation."""

import uuid
from uuid import UUID

import pytest
from sqlalchemy import text

from app.core.tenancy import tenant_session
from tests.modules.bench.helpers import add_candidate, bench, list_bench, put_on_bench
from tests.support import API, actions, invite_and_accept, signup


@pytest.fixture
def owner(client):
    return signup(client)


def test_add_set_status_assign_and_remove_in_bulk(client, owner, admin_engine):
    recruiter = invite_and_accept(client, owner)
    ids = [add_candidate(owner, f"Person {i}") for i in range(3)]

    body = bench(client, owner, candidate_ids=ids, action="add", bench_status="marketing").json()
    assert body == {"updated": 3, "unchanged": 0, "not_found": 0}
    assert {i["bench_status"] for i in list_bench(client, owner)["items"]} == {"marketing"}
    # Already on the bench: nothing changes.
    assert bench(client, owner, candidate_ids=ids, action="add").json()["unchanged"] == 3

    body = bench(
        client, owner, candidate_ids=ids[:2], action="set_status", bench_status="submitted"
    )
    assert body.json()["updated"] == 2
    assign = {"action": "assign_owner", "marketing_owner_user_id": recruiter.user_id}
    body = bench(client, owner, candidate_ids=ids, **assign)
    assert body.json()["updated"] == 3
    assert {i["marketing_owner"]["name"] for i in list_bench(client, owner)["items"]} == {
        "Riley Recruiter"
    }
    body = bench(
        client, owner, candidate_ids=ids[:1], action="assign_owner", marketing_owner_user_id=None
    )
    assert body.json()["updated"] == 1

    assert bench(client, owner, candidate_ids=ids, action="remove").json()["updated"] == 3
    assert list_bench(client, owner)["total"] == 0
    logged = actions(admin_engine, owner.agency_id)
    assert logged.count("candidate.bench_added") == 3
    assert logged.count("candidate.bench_status_changed") == 2
    assert logged.count("candidate.bench_removed") == 3


def test_status_and_owner_changes_skip_people_off_the_bench(client, owner):
    on, off = add_candidate(owner, "On Bench"), add_candidate(owner, "Off Bench")
    put_on_bench(client, owner, on)
    body = bench(client, owner, candidate_ids=[on, off], action="set_status", bench_status="paused")
    assert body.json() == {"updated": 1, "unchanged": 1, "not_found": 0}


@pytest.mark.parametrize(
    "body",
    [
        {"action": "set_status"},
        {"action": "assign_owner"},
        {"action": "promote"},
        {"action": "add", "candidate_ids": []},
        {"action": "add", "candidate_ids": [str(uuid.uuid4()) for _ in range(201)]},
    ],
)
def test_malformed_actions_are_refused(client, owner, body):
    body = {"candidate_ids": [str(uuid.uuid4())]} | body
    assert bench(client, owner, **body).status_code == 422


def test_an_inactive_or_foreign_owner_is_refused(client, owner):
    cid = add_candidate(owner, "Owner Check")
    put_on_bench(client, owner, cid)
    other = signup(client, agency_name="Other Agency")
    assign = {"action": "assign_owner", "marketing_owner_user_id": other.user_id}
    response = bench(client, owner, candidate_ids=[cid], **assign)
    assert response.status_code == 400


def test_another_agencys_consultants_are_invisible(client, owner):
    other = signup(client, agency_name="Other Agency")
    theirs = add_candidate(other, "Their Consultant")
    put_on_bench(client, other, theirs)
    assert list_bench(client, owner)["total"] == 0
    body = bench(client, owner, candidate_ids=[theirs], action="remove").json()
    assert body == {"updated": 0, "unchanged": 0, "not_found": 1}
    assert list_bench(client, other)["total"] == 1
    response = client.patch(
        f"{API}/candidates/{theirs}", json={"bench_status": "placed"}, headers=owner.headers
    )
    assert response.status_code == 404
    with tenant_session(UUID(owner.agency_id)) as db:
        assert db.execute(text("SELECT count(*) FROM candidates WHERE is_bench")).scalar() == 0


def test_bench_sales_is_on_by_default_and_admins_can_switch_it(client, owner, admin_engine):
    me = client.get(f"{API}/auth/me", headers=owner.headers).json()
    assert me["agency"]["bench_sales_enabled"] is True

    recruiter = invite_and_accept(client, owner)
    response = client.patch(
        f"{API}/agency/settings", json={"bench_sales_enabled": False}, headers=recruiter.headers
    )
    assert response.status_code == 403

    response = client.patch(
        f"{API}/agency/settings", json={"bench_sales_enabled": False}, headers=owner.headers
    )
    assert response.status_code == 200 and response.json()["bench_sales_enabled"] is False
    assert (
        client.get(f"{API}/auth/me", headers=recruiter.headers).json()["agency"][
            "bench_sales_enabled"
        ]
        is False
    )
    # The same value again writes nothing.
    client.patch(
        f"{API}/agency/settings", json={"bench_sales_enabled": False}, headers=owner.headers
    )
    assert actions(admin_engine, owner.agency_id).count("agency.settings_updated") == 1
    response = client.patch(f"{API}/agency/settings", json={"theme": "dark"}, headers=owner.headers)
    assert response.status_code == 422
