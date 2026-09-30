"""A recruiter's corrections, taking a posting out of a wrong group, the second look for
duplicates after the parse, and agencies kept apart."""

import pytest

from tests.modules.jobs.helpers import answer_with, parsed_job
from tests.modules.requirements.helpers import feed_ids, fixture, get, paste, posting
from tests.support import API, activity_rows, signup


@pytest.fixture
def owner(client):
    return signup(client)


def patch(client, account, job_id, body):
    return client.patch(f"{API}/requirements/{job_id}", json=body, headers=account.headers)


def test_a_recruiters_correction_wins_over_the_classifier(client, owner, llm, admin_engine):
    created = paste(client, owner, posting(terms="W2 only"))
    assert created["c2c_allowed"] is False and created["id"] not in feed_ids(client, owner)

    response = patch(
        client,
        owner,
        created["id"],
        {"c2c_allowed": True, "tax_terms": ["w2", "c2c"], "work_auth_blocked": ["h1b"]},
    )
    assert response.status_code == 200, response.text
    edited = response.json()
    assert (edited["c2c_allowed"], edited["c2c_confidence"]) == (True, "1.00")
    assert edited["tax_terms"] == ["c2c", "w2"] and edited["work_auth_blocked"] == ["h1b"]
    assert {"c2c_allowed", "tax_terms", "work_auth_blocked"} <= set(edited["edited_fields"])
    assert created["id"] in feed_ids(client, owner)

    # A re-read (the parse runs the classifier again) keeps the edits.
    answer_with(llm, parsed_job("Senior Java Developer", c2c_allowed=False))
    reparsed = client.post(f"{API}/jobs/{created['id']}/reparse", headers=owner.headers)
    assert reparsed.status_code == 200, reparsed.text
    after = get(client, owner, created["id"])
    assert after["parse_status"] == "parsed"
    assert (after["c2c_allowed"], after["tax_terms"]) == (True, ["c2c", "w2"])
    updates = [
        row
        for row in activity_rows(admin_engine, owner.agency_id)
        if row["action"] == "requirement.updated"
    ]
    assert updates[0]["metadata"]["fields"] == ["c2c_allowed", "tax_terms", "work_auth_blocked"]


def test_edit_validation(client, owner):
    created = paste(client, owner, posting(terms="C2C"))
    both = patch(
        client, owner, created["id"], {"work_auth_allowed": ["h1b"], "work_auth_blocked": ["h1b"]}
    )
    assert both.status_code == 400
    assert patch(client, owner, created["id"], {"tax_terms": ["corp"]}).status_code == 422
    assert patch(client, owner, created["id"], {"posting_url": "ftp://x"}).status_code == 422
    early = patch(client, owner, created["id"], {"expires_at": "2020-01-01T00:00:00Z"})
    assert early.status_code == 400
    # Nothing sent that differs: no change, no activity needed.
    same = patch(client, owner, created["id"], {"c2c_allowed": True})
    assert same.status_code == 200


def test_apply_details_can_be_corrected(client, owner):
    created = paste(client, owner, posting(terms="C2C"))
    edited = patch(
        client,
        owner,
        created["id"],
        {
            "apply_method": "portal",
            "posting_url": "https://vendor.example/apply/7",
            "end_client": "",
            "vendor_contact_email": "Desk@Vendor.example",
        },
    ).json()
    assert (edited["apply_method"], edited["posting_url"]) == (
        "portal",
        "https://vendor.example/apply/7",
    )
    assert (edited["end_client"], edited["vendor_contact_email"]) == (None, "desk@vendor.example")


def test_a_wrongly_grouped_posting_can_be_taken_out(client, owner, admin_engine):
    first, second, third = (
        paste(client, owner, fixture(name)) for name in ("d01a.txt", "d01b.txt", "d01c.txt")
    )
    assert {second["dedupe_group_id"], third["dedupe_group_id"]} == {first["id"]}

    response = client.post(f"{API}/requirements/{second['id']}/ungroup", headers=owner.headers)
    assert response.status_code == 200, response.text
    assert response.json()["dedupe_group_id"] == second["id"]
    assert response.json()["also_posted_by"] == []

    # Taking out the posting the group is named after: the others stay together.
    response = client.post(f"{API}/requirements/{first['id']}/ungroup", headers=owner.headers)
    assert response.json()["dedupe_group_id"] == first["id"]
    assert get(client, owner, third["id"])["dedupe_group_id"] == third["id"]

    again = client.post(f"{API}/requirements/{first['id']}/ungroup", headers=owner.headers)
    assert again.status_code == 409
    moves = [
        row
        for row in activity_rows(admin_engine, owner.agency_id)
        if row["action"] == "requirement.ungrouped"
    ]
    assert len(moves) == 2


SHORT_COPY = """Hello,
Lakshmi here from Aspenwise. We need a Senior Java Developer for the payments modernization
program at our banking client, building Spring Boot microservices with Apache Kafka.
End Client: Harrowgate Financial Services
Location: Charlotte, NC
Stack: Java, Spring Boot, Kafka, REST APIs, Oracle, MongoDB, Docker, OpenShift, Jenkins.
Nice: Kubernetes, card payments, ACH, ISO 20022, observability, Grafana, Splunk, Dynatrace.
C2C. Send resumes to lakshmi@aspenwise.example
"""


def test_the_parse_gives_a_second_look_for_duplicates(client, owner, llm, admin_engine):
    """A short rewrite for the same end client shares about half the wording and names no
    title, so intake keeps it apart. Once the parse reads the same title for both, it joins
    the first posting's group."""
    first = paste(client, owner, posting(terms="C2C"))  # parse fails: no fake answer yet
    answer_with(
        llm,
        parsed_job(
            "Senior Java Developer",
            must_have_skills=["Java", "Spring Boot", "Kafka"],
            nice_to_have_skills=[],
            location={"city": "Charlotte", "state": "NC", "country": "US"},
        ),
    )
    second = paste(client, owner, SHORT_COPY)
    assert second["dedupe_group_id"] == second["id"]  # at intake
    assert get(client, owner, second["id"])["dedupe_group_id"] == first["id"]  # after the parse
    grouped = [
        row
        for row in activity_rows(admin_engine, owner.agency_id)
        if row["action"] == "requirement.grouped"
    ]
    assert [row["entity_id"] for row in grouped] == [second["id"]]


def test_agencies_never_see_or_group_with_each_other(client, owner):
    other = signup(client, agency_name="Other Staffing")
    mine = paste(client, owner, fixture("d01a.txt"))
    theirs = paste(client, other, fixture("d01b.txt"))
    assert theirs["dedupe_group_id"] == theirs["id"]  # the same role, but another agency
    assert mine["vendor"]["id"] != theirs["vendor"]["id"]
    assert feed_ids(client, other, c2c="all") == {theirs["id"]}
    for path in (f"/requirements/{mine['id']}", f"/vendors/{mine['vendor']['id']}"):
        assert client.get(f"{API}{path}", headers=other.headers).status_code == 404
    assert patch(client, other, mine["id"], {"c2c_allowed": False}).status_code == 404
    ungroup = client.post(f"{API}/requirements/{mine['id']}/ungroup", headers=other.headers)
    assert ungroup.status_code == 404


def test_signed_out_requests_are_refused(client):
    assert client.get(f"{API}/requirements").status_code == 401
    assert client.get(f"{API}/vendors").status_code == 401
