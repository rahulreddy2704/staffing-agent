"""Test ATS routes."""

import pytest

from tests.support import API, signup


@pytest.fixture
def owner(client):
    return signup(client)


def test_ats_catalog(client):
    """Test catalog endpoint (public)."""
    resp = client.get(f"{API}/ats/catalog")
    assert resp.status_code == 200
    data = resp.json()
    assert "providers" in data
    assert len(data["providers"]) == 3


def test_list_connections_requires_auth(client):
    """Test list connections requires authentication."""
    resp = client.get(f"{API}/ats/connections")
    assert resp.status_code == 401


def test_list_connections(client, owner):
    """Test list connections with auth."""
    resp = client.get(f"{API}/ats/connections", headers=owner.headers)
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert isinstance(data["items"], list)


def test_create_connection(client, owner):
    """Test create connection."""
    resp = client.post(
        f"{API}/ats/connections",
        json={
            "provider": "bullhorn",
            "config": {"client_id": "test"},
            "secret": "token123",
        },
        headers=owner.headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["provider"] == "bullhorn"
    assert data["status"] == "disconnected"
    assert "secret" not in data
    assert "id" in data


def test_create_duplicate_provider(client, owner):
    """Test can't create duplicate provider."""
    client.post(
        f"{API}/ats/connections",
        json={"provider": "bullhorn", "secret": "token1"},
        headers=owner.headers,
    )
    resp = client.post(
        f"{API}/ats/connections",
        json={"provider": "bullhorn", "secret": "token2"},
        headers=owner.headers,
    )
    assert resp.status_code == 400


def test_get_connection(client, owner):
    """Test get connection."""
    create_resp = client.post(
        f"{API}/ats/connections",
        json={"provider": "ceipal", "secret": "key"},
        headers=owner.headers,
    )
    conn_id = create_resp.json()["id"]

    resp = client.get(f"{API}/ats/connections/{conn_id}", headers=owner.headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == conn_id


def test_update_connection(client, owner):
    """Test update connection."""
    create_resp = client.post(
        f"{API}/ats/connections",
        json={"provider": "jobdiva", "secret": "old"},
        headers=owner.headers,
    )
    conn_id = create_resp.json()["id"]

    resp = client.patch(
        f"{API}/ats/connections/{conn_id}",
        json={"config": {"new_key": "value"}, "secret": "new"},
        headers=owner.headers,
    )
    assert resp.status_code == 200
    assert resp.json()["config"]["new_key"] == "value"


def test_delete_connection(client, owner):
    """Test delete connection."""
    create_resp = client.post(
        f"{API}/ats/connections",
        json={"provider": "bullhorn", "secret": "token"},
        headers=owner.headers,
    )
    conn_id = create_resp.json()["id"]

    resp = client.delete(f"{API}/ats/connections/{conn_id}", headers=owner.headers)
    assert resp.status_code == 204

    # Verify deleted
    resp = client.get(f"{API}/ats/connections/{conn_id}", headers=owner.headers)
    assert resp.status_code == 404


def test_test_connection(client, owner):
    """Test health check endpoint."""
    create_resp = client.post(
        f"{API}/ats/connections",
        json={"provider": "bullhorn", "secret": "token"},
        headers=owner.headers,
    )
    conn_id = create_resp.json()["id"]

    resp = client.post(f"{API}/ats/connections/{conn_id}/test", headers=owner.headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert "Connected" in data["message"]


def test_run_connection(client, owner):
    """Test manual sync endpoint."""
    create_resp = client.post(
        f"{API}/ats/connections",
        json={"provider": "bullhorn", "secret": "token"},
        headers=owner.headers,
    )
    conn_id = create_resp.json()["id"]

    resp = client.post(f"{API}/ats/connections/{conn_id}/run", headers=owner.headers)
    assert resp.status_code == 202
    assert resp.json()["queued"] is True


def test_list_runs(client, owner):
    """Test list runs endpoint."""
    create_resp = client.post(
        f"{API}/ats/connections",
        json={"provider": "ceipal", "secret": "key"},
        headers=owner.headers,
    )
    conn_id = create_resp.json()["id"]

    resp = client.get(f"{API}/ats/connections/{conn_id}/runs", headers=owner.headers)
    assert resp.status_code == 200
    assert resp.json()["items"] == []
