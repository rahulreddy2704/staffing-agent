"""Client companies."""

import pytest

from tests.support import API, actions, signup


@pytest.fixture
def owner(client):
    return signup(client)


def create(client, account, **body):
    return client.post(f"{API}/clients", json=body, headers=account.headers)


def test_clients_are_created_with_contacts_and_logged(client, owner, admin_engine):
    response = create(
        client,
        owner,
        name="Contoso Health, Inc.",
        website="https://contoso-health.example",
        contacts=[
            {
                "name": "Priya Shah",
                "email": "Priya@Contoso.example",
                "phone": "(214) 555-0100",
                "title": "HR",
            }
        ],
        notes="MSP: Beeline",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["contacts"] == [
        {
            "name": "Priya Shah",
            "email": "priya@contoso.example",
            "phone": "+12145550100",
            "title": "HR",
        }
    ]
    assert "client.created" in actions(admin_engine, owner.agency_id)


@pytest.mark.parametrize(
    "variant", ["contoso health", "CONTOSO HEALTH INC.", "Contoso Health, LLC"]
)
def test_the_same_company_under_another_spelling_is_a_conflict(client, owner, variant):
    create(client, owner, name="Contoso Health, Inc.")
    response = create(client, owner, name=variant)
    assert response.status_code == 409
    assert "Contoso Health, Inc." in response.json()["detail"]


def test_clients_are_listed_searched_and_edited(client, owner, admin_engine):
    contoso = create(client, owner, name="Contoso Health").json()
    create(client, owner, name="Fabrikam Logistics")
    names = [c["name"] for c in client.get(f"{API}/clients", headers=owner.headers).json()["items"]]
    assert names == ["Contoso Health", "Fabrikam Logistics"]
    found = client.get(f"{API}/clients", params={"q": "fabri"}, headers=owner.headers).json()[
        "items"
    ]
    assert [c["name"] for c in found] == ["Fabrikam Logistics"]

    updated = client.patch(
        f"{API}/clients/{contoso['id']}", json={"notes": "Net 30"}, headers=owner.headers
    ).json()
    assert updated["notes"] == "Net 30"
    rename = client.patch(
        f"{API}/clients/{contoso['id']}",
        json={"name": "Fabrikam Logistics Inc"},
        headers=owner.headers,
    )
    assert rename.status_code == 409
    assert "client.updated" in actions(admin_engine, owner.agency_id)


def test_bad_contacts_are_rejected(client, owner):
    for contact in (
        {"name": "X", "email": "not-an-email"},
        {"name": "X", "phone": "12"},
        {"email": "a@b.co"},
    ):
        assert create(client, owner, name="Acme", contacts=[contact]).status_code == 422


def test_clients_belong_to_one_agency(client, owner):
    contoso = create(client, owner, name="Contoso Health").json()
    other = signup(client, agency_name="Other Agency")
    assert client.get(f"{API}/clients/{contoso['id']}", headers=other.headers).status_code == 404
    assert client.get(f"{API}/clients", headers=other.headers).json()["items"] == []
    # The same company can be a client of both agencies.
    assert create(client, other, name="Contoso Health").status_code == 201
    job = client.post(
        f"{API}/jobs", json={"title": "X", "client_id": contoso["id"]}, headers=other.headers
    )
    assert job.status_code == 400
