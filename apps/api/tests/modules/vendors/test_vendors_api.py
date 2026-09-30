"""Vendors: found by email domain, else by name; listed with their requirement counts;
corrected by a recruiter."""

import pytest

from tests.modules.requirements.helpers import paste, posting
from tests.support import API, actions, signup


@pytest.fixture
def owner(client):
    return signup(client)


def vendors(client, account, **params):
    response = client.get(f"{API}/vendors", params=params, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_postings_from_one_domain_share_a_vendor_and_its_contacts(client, owner, admin_engine):
    first = paste(client, owner, posting("Java Developer", terms="C2C"))
    second = paste(
        client,
        owner,
        posting(
            "SAP MM Consultant", terms="C2C", skill="SAP MM", contact="anil@rivulettech.example"
        ),
    )
    assert first["vendor"]["id"] == second["vendor"]["id"]
    listed = vendors(client, owner)
    assert listed["total"] == 1
    vendor = listed["items"][0]
    assert (vendor["company"], vendor["domain"], vendor["requirement_count"]) == (
        "Rivulet Tech Solutions",
        "rivulettech.example",
        2,
    )
    assert [c["email"] for c in vendor["contacts"]] == [
        "srikanth@rivulettech.example",
        "anil@rivulettech.example",
    ]
    assert actions(admin_engine, owner.agency_id).count("vendor.created") == 1


def test_free_mail_vendors_are_found_by_name(client, owner):
    one = paste(
        client, owner, posting(terms="C2C", vendor="Aarav Infotech", contact="sai@gmail.com")
    )
    two = paste(
        client,
        owner,
        posting(
            "Python Developer",
            terms="C2C",
            skill="Python",
            vendor="Aarav Infotech",
            contact="ravi@gmail.com",
        ),
    )
    assert one["vendor"]["id"] == two["vendor"]["id"]
    assert one["vendor"]["domain"] is None


def test_a_posting_that_names_no_vendor_has_none(client, owner):
    created = paste(
        client,
        owner,
        "Java Developer, Charlotte NC, 12 months, C2C. Spring Boot, Kafka, Oracle, Docker.",
    )
    assert created["vendor"] is None


def test_a_recruiter_corrects_a_vendor(client, owner, admin_engine):
    vendor_id = paste(client, owner, posting(terms="C2C"))["vendor"]["id"]
    response = client.patch(
        f"{API}/vendors/{vendor_id}",
        json={"company": "Rivulet Technologies", "tier": 1, "notes": "Prime vendor for banks"},
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["company"], body["tier"], body["notes"]) == (
        "Rivulet Technologies",
        1,
        "Prime vendor for banks",
    )
    assert "vendor.updated" in actions(admin_engine, owner.agency_id)
    assert vendors(client, owner, q="rivulet")["total"] == 1
    assert vendors(client, owner, q="nomatch")["total"] == 0


def test_vendor_edit_validation(client, owner):
    first = paste(client, owner, posting(terms="C2C"))["vendor"]["id"]
    paste(
        client,
        owner,
        posting(
            "Python Developer",
            terms="C2C",
            skill="Python",
            vendor="Crestline IT Partners LLC",
            contact="ana@crestline.example",
        ),
    )
    url = f"{API}/vendors/{first}"
    assert client.patch(url, json={"domain": "gmail.com"}, headers=owner.headers).status_code == 422
    assert client.patch(url, json={"tier": 4}, headers=owner.headers).status_code == 422
    taken = client.patch(url, json={"domain": "crestline.example"}, headers=owner.headers)
    assert taken.status_code == 409
    renamed = client.patch(
        url, json={"company": "Crestline IT Partners, LLC"}, headers=owner.headers
    )
    assert renamed.status_code == 409
    assert client.get(f"{API}/vendors/{first}", headers=owner.headers).json()["company"] == (
        "Rivulet Tech Solutions"
    )
