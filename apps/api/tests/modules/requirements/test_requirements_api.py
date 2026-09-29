"""Requirements through the API: paste intake, classification, grouping and the C2C feed.
Tasks run inline; without a fake LLM answer the parse fails, and the requirement is still
classified and in the feed (the classifier needs no AI)."""

from datetime import UTC, datetime, timedelta

import pytest

from tests.modules.jobs.helpers import answer_with, parsed_job
from tests.modules.requirements.helpers import feed, feed_ids, fixture, get, paste, posting
from tests.support import API, actions, execute_as_owner, signup


@pytest.fixture
def owner(client):
    return signup(client)


def test_a_pasted_vendor_requirement_is_classified_and_in_the_feed(client, owner, admin_engine):
    created = paste(
        client,
        owner,
        posting(terms="Tax Terms: C2C only", visa="Visa: USC/GC/H4-EAD. No H1B. No third party"),
        posting_url="https://jobs.example/req/88",
    )
    assert (created["status"], created["source"]) == ("active", "paste")
    assert (created["c2c_allowed"], created["c2c_confidence"]) == (True, "0.95")
    assert created["tax_terms"] == ["c2c"]
    assert created["work_auth_allowed"] == ["green_card", "h4_ead", "us_citizen"]
    assert created["work_auth_blocked"] == ["h1b"]
    assert created["third_party_ok"] is False
    assert created["end_client"] == "Harrowgate Financial Services"
    assert created["vendor_contact_email"] == "srikanth@rivulettech.example"
    assert created["vendor"]["company"] == "Rivulet Tech Solutions"
    assert created["vendor"]["domain"] == "rivulettech.example"
    assert (created["apply_method"], created["posting_url"]) == (
        "email",
        "https://jobs.example/req/88",
    )
    # Title and location come from the posting's own lines until the parse reads them.
    assert (created["title"], created["city"], created["state"]) == (
        "Senior Java Developer",
        "Charlotte",
        "NC",
    )
    received = datetime.fromisoformat(created["received_at"])
    assert datetime.fromisoformat(created["expires_at"]) - received == timedelta(days=14)
    assert created["dedupe_group_id"] == created["id"] and created["also_posted_by"] == []
    assert created["is_open"] is True
    evidence = {item["field"] for item in created["classification"]["evidence"]}
    assert {"tax_terms", "work_auth_allowed", "work_auth_blocked", "third_party_ok"} <= evidence
    # No AI key in tests: the parse (queued at intake) fails, and the requirement stands.
    assert created["parse_status"] == "queued"
    assert get(client, owner, created["id"])["parse_status"] == "failed"
    assert feed_ids(client, owner) == {created["id"]}
    assert {"requirement.created", "vendor.created", "job.parse_failed"} <= set(
        actions(admin_engine, owner.agency_id)
    )


def test_the_parse_fills_skills_and_rates_but_the_classifier_keeps_the_terms(client, owner, llm):
    job = parsed_job(
        "Senior Java Developer",
        c2c_allowed=None,
        work_authorization_allowed=[],
        work_authorization_statement=None,
        rates={"bill_rate": 68, "pay_rate_min": None, "pay_rate_max": None, "rate_unit": "hour"},
    )
    answer_with(llm, job)
    text = posting(terms="Rate: $68/hr C2C", visa="Visa: USC, GC")
    created = get(client, owner, paste(client, owner, text)["id"])
    assert created["parse_status"] == "parsed"
    # PostgreSQL isn't in the posting, so grounding drops it (the parse's rule 6 check).
    assert created["must_have_skills"] == ["Java", "Spring Boot"]
    assert created["bill_rate"] == "68.00"
    # The LLM said nothing about C2C or visas; the classifier's findings stay.
    assert created["c2c_allowed"] is True
    assert created["work_auth_allowed"] == ["green_card", "us_citizen"]


def test_w2_only_and_no_c2c_roles_are_hidden_from_the_c2c_feed(client, owner):
    """Done-when: "W2 only" and "no C2C" roles are hidden from the C2C feed."""
    c2c = paste(client, owner, posting("Java Developer", terms="Rate: $70/hr C2C"))
    w2 = paste(client, owner, posting("Python Developer", terms="W2 only", skill="Python"))
    no_c2c = paste(
        client, owner, posting(".NET Developer", terms="No C2C for this role", skill=".NET Core")
    )
    unknown = paste(client, owner, posting("QA Engineer", terms="Duration: 12 months", skill="QA"))
    assert (w2["c2c_allowed"], no_c2c["c2c_allowed"], unknown["c2c_allowed"]) == (
        False,
        False,
        None,
    )
    assert feed_ids(client, owner) == {c2c["id"]}
    assert feed_ids(client, owner, c2c="include_unknown") == {c2c["id"], unknown["id"]}
    assert feed_ids(client, owner, c2c="all") == {c2c["id"], w2["id"], no_c2c["id"], unknown["id"]}


def test_the_same_role_from_three_vendors_shows_as_one_group(client, owner):
    """Done-when: the same role posted by 3 vendors shows as 1 group."""
    copies = [paste(client, owner, fixture(name)) for name in ("d01a.txt", "d01b.txt", "d01c.txt")]
    other = paste(client, owner, fixture("n01.txt"))  # same title, another city and client
    groups = {item["dedupe_group_id"] for item in copies}
    assert groups == {copies[0]["id"]}
    assert other["dedupe_group_id"] == other["id"]
    assert len({item["vendor"]["id"] for item in copies}) == 3

    body = feed(client, owner, c2c="all")
    assert body["total"] == 2
    by_group = {group["group_id"]: group["items"] for group in body["groups"]}
    assert {item["id"] for item in by_group[copies[0]["id"]]} == {c["id"] for c in copies}
    detail = get(client, owner, copies[1]["id"])
    assert {item["id"] for item in detail["also_posted_by"]} == {copies[0]["id"], copies[2]["id"]}


def test_a_group_lists_only_the_members_that_match(client, owner):
    c2c = paste(client, owner, posting(terms="Rate: $70/hr C2C"))
    w2 = paste(client, owner, posting(terms="W2 only", vendor="Aspenwise Technologies Inc"))
    assert w2["dedupe_group_id"] == c2c["id"]
    body = feed(client, owner)
    assert body["total"] == 1
    assert [item["id"] for item in body["groups"][0]["items"]] == [c2c["id"]]


def test_feed_filters(client, owner, llm):
    java = parsed_job(
        "Senior Java Developer",
        c2c_allowed=True,
        remote_type="hybrid",
        location={"city": "Charlotte", "state": "NC", "country": "US"},
    )
    python = parsed_job(
        "Python Data Engineer",
        must_have_skills=["Python", "Airflow"],
        nice_to_have_skills=["AWS Glue"],
        location={"city": "Austin", "state": "TX", "country": "US"},
        remote_type="remote",
        rates={"bill_rate": 55, "pay_rate_min": None, "pay_rate_max": None, "rate_unit": "hour"},
    )
    answer_with(llm, java, python)
    first = paste(
        client,
        owner,
        posting("Senior Java Developer", terms="Rate: $95/hr C2C", visa="USC/GC only"),
    )
    second = paste(
        client,
        owner,
        posting(
            "Python Data Engineer",
            terms="Rate: $55/hr C2C",
            location="Remote (Austin, TX)",
            client="Kettleby Freight Lines",
            skill="Python Airflow, AWS Glue",
            vendor="Crestline IT Partners LLC",
            contact="ana@crestline.example",
        ),
        posted_at=(datetime.now(UTC) - timedelta(days=5)).isoformat(),
    )
    ids = {first["id"], second["id"]}
    assert feed_ids(client, owner) == ids
    assert feed_ids(client, owner, skill="python") == {second["id"]}
    assert feed_ids(client, owner, skill=["Java", "kafka"]) == {first["id"]}
    assert feed_ids(client, owner, skill="aws glue") == {second["id"]}  # a nice-to-have
    assert feed_ids(client, owner, visa="h1b") == {second["id"]}  # the other is USC/GC only
    assert feed_ids(client, owner, visa="green_card") == ids
    assert feed_ids(client, owner, rate_min=60) == {first["id"]}  # $95/hr vs $55/hr
    assert feed_ids(client, owner, location="TX") == {second["id"]}
    assert feed_ids(client, owner, location="texas") == {second["id"]}
    assert feed_ids(client, owner, location="charlotte") == {first["id"]}
    assert feed_ids(client, owner, remote="remote") == {second["id"]}
    assert feed_ids(client, owner, posted_within_days=3) == {first["id"]}
    assert feed_ids(client, owner, vendor_id=second["vendor"]["id"]) == {second["id"]}
    assert feed_ids(client, owner, q="airflow") == {second["id"]}


def test_stale_requirements_leave_the_feed(client, owner, admin_engine):
    old = paste(
        client,
        owner,
        posting("Java Developer", terms="C2C"),
        posted_at=(datetime.now(UTC) - timedelta(days=20)).isoformat(),
    )
    fresh = paste(client, owner, posting("SAP MM Consultant", terms="C2C", skill="SAP MM"))
    assert datetime.fromisoformat(old["expires_at"]) < datetime.now(UTC)
    assert old["is_open"] is False
    assert feed_ids(client, owner) == {fresh["id"]}
    assert feed_ids(client, owner, include_expired=True) == {old["id"], fresh["id"]}

    execute_as_owner(
        admin_engine,
        "UPDATE job_orders SET status = 'closed' WHERE id = :id",
        id=fresh["id"],
    )
    assert feed_ids(client, owner) == set()


def test_a_posting_date_in_the_future_is_ignored(client, owner):
    created = paste(
        client,
        owner,
        posting(terms="C2C"),
        posted_at=(datetime.now(UTC) + timedelta(days=3)).isoformat(),
    )
    assert created["posted_at"] is None


def test_requirements_stay_out_of_the_jobs_list(client, owner):
    requirement = paste(client, owner, posting(terms="C2C"))
    listed = client.get(f"{API}/jobs", headers=owner.headers).json()
    assert requirement["id"] not in {job["id"] for job in listed["items"]}
    external = client.get(
        f"{API}/jobs", params={"kind": "external_requirement"}, headers=owner.headers
    ).json()
    assert [job["id"] for job in external["items"]] == [requirement["id"]]
    # The job detail still opens it (the requirement page reuses it).
    assert client.get(f"{API}/jobs/{requirement['id']}", headers=owner.headers).status_code == 200


def test_paste_validation(client, owner):
    short = client.post(
        f"{API}/requirements/intake/paste", json={"text": "C2C java"}, headers=owner.headers
    )
    assert short.status_code == 422
    naive = client.post(
        f"{API}/requirements/intake/paste",
        json={"text": posting(), "posted_at": "2026-09-01T10:00:00"},
        headers=owner.headers,
    )
    assert naive.status_code == 422
    bad_url = client.post(
        f"{API}/requirements/intake/paste",
        json={"text": posting(), "posting_url": "javascript:alert(1)"},
        headers=owner.headers,
    )
    assert bad_url.status_code == 422


def test_a_client_job_order_is_not_a_requirement(client, owner):
    job = client.post(f"{API}/jobs", json={"title": "Office Manager"}, headers=owner.headers).json()
    assert client.get(f"{API}/requirements/{job['id']}", headers=owner.headers).status_code == 404
