"""BS1's raw postings become requirements: after a source run, from its fake inbox or board.
Tasks run inline, so a run's postings are requirements by the time the run request returns."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.tenancy import tenant_session
from app.modules.jobs.models import JobOrder
from app.modules.requirements import ingest
from tests.modules.requirements.helpers import feed, feed_ids, get
from tests.modules.sources import vendor_emails
from tests.modules.sources.helpers import (
    create_source,
    dice_item,
    dice_source,
    email_source,
    postings,
    run_now,
)
from tests.support import activity_rows, execute_as_owner, signup


@pytest.fixture(autouse=True)
def _fixture_emails_sent_today(monkeypatch):
    """The fixture inbox is dated 2026-09-29; requirements older than 14 days aren't made."""
    monkeypatch.setattr(vendor_emails, "BASE_TIME", datetime.now(UTC) - timedelta(hours=2))


@pytest.fixture
def owner(client):
    return signup(client)


def requirements_of(agency_id) -> list[JobOrder]:
    with tenant_session(uuid.UUID(agency_id)) as db:
        return list(db.scalars(select(JobOrder).where(JobOrder.raw_posting_id.is_not(None))))


def test_a_vendor_inbox_run_makes_a_requirement_of_every_new_posting(
    client, owner, providers, admin_engine
):
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])

    raw = postings(client, owner)["items"]
    made = requirements_of(owner.agency_id)
    assert len(made) == len(raw) == vendor_emails.expected_postings()
    assert {str(job.raw_posting_id) for job in made} == {item["id"] for item in raw}
    assert {job.source for job in made} == {"inbox"}
    assert {str(job.source_id) for job in made} == {source["id"]}

    # Each keeps its email's subject line and sender, which the classifier and extractor read.
    job = made[0]
    detail = get(client, owner, str(job.id))
    assert detail["description_raw"].startswith("Subject: ")
    assert detail["origin"] == {
        "id": source["id"],
        "name": "Vendor inbox",
        "adapter": "email_inbox",
    }
    assert detail["vendor_contact_email"]
    created = [
        row
        for row in activity_rows(admin_engine, owner.agency_id)
        if row["action"] == "requirement.created"
    ]
    assert len(created) == len(made)
    assert {row["actor_type"] for row in created} == {"system"}
    assert {row["metadata"]["source_id"] for row in created} == {source["id"]}


def test_running_again_makes_no_second_requirement(client, owner, providers, admin_engine):
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    before = len(requirements_of(owner.agency_id))

    execute_as_owner(
        admin_engine, "UPDATE sources SET cursor = '{}' WHERE id = :id", id=source["id"]
    )
    execute_as_owner(
        admin_engine,
        "UPDATE sources SET last_run_at = now() - interval '1 hour' WHERE id = :id",
        id=source["id"],
    )
    run_now(client, owner, source["id"])
    assert len(requirements_of(owner.agency_id)) == before
    # And the task itself is safe to run twice.
    assert ingest.ingest_pending(uuid.UUID(owner.agency_id)).created == 0


def test_a_dice_posting_reads_the_boards_fields(client, owner, providers):
    now = datetime.now(UTC).isoformat()
    providers.apify.items = {
        "Java Developer": [
            dice_item("d-1", "Java Developer", posted_date=now, easy_apply=True),
            dice_item(
                "d-2",
                "Java Architect",
                posted_date=now,
                employment_type="FULLTIME",
                description="<p>Java Architect for our platform team.</p>",
            ),
        ]
    }
    source = create_source(client, owner, dice_source())
    run_now(client, owner, source["id"])

    body = feed(client, owner, c2c="all")
    items = {item["title"]: item for group in body["groups"] for item in group["items"]}
    third_party, full_time = items["Java Developer"], items["Java Architect"]
    # Dice's "Third Party" employment type is its corp-to-corp flag.
    assert (third_party["c2c_allowed"], third_party["tax_terms"]) == (True, ["c2c"])
    assert third_party["apply_method"] == "easy_apply"
    assert third_party["posting_url"] == "https://www.dice.com/job-detail/d-1"
    assert third_party["vendor"]["company"] == "Prime Vendor Inc"
    assert (third_party["city"], third_party["state"]) == ("Dallas", "TX")
    assert third_party["source"] == "board" and third_party["origin"]["name"] == "Dice"
    assert full_time["c2c_allowed"] is False
    assert full_time["apply_method"] == "portal"
    assert feed_ids(client, owner) == {third_party["id"]}
    assert feed_ids(client, owner, source_id=source["id"], c2c="all") == set(
        item["id"] for item in items.values()
    )


def test_postings_stored_before_the_hookup_are_made_later_unless_stale(
    client, owner, providers, monkeypatch, admin_engine
):
    monkeypatch.setattr(ingest, "queue", lambda db, agency_id: None)
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    raw = postings(client, owner)["items"]
    assert requirements_of(owner.agency_id) == []

    # One of them is a month old: past the freshness window, it's left alone.
    execute_as_owner(
        admin_engine,
        "UPDATE raw_postings SET posted_at = now() - interval '30 days' WHERE id = :id",
        id=raw[0]["id"],
    )
    result = ingest.ingest_pending(uuid.UUID(owner.agency_id), limit=5)
    assert (result.created, result.failed, result.remaining) == (5, 0, True)
    ingest.ingest_pending(uuid.UUID(owner.agency_id))
    made = {str(job.raw_posting_id) for job in requirements_of(owner.agency_id)}
    assert made == {item["id"] for item in raw[1:]}


def test_a_posting_that_fails_doesnt_stop_the_others(client, owner, providers, monkeypatch):
    from app.modules.requirements import postings as mapping

    real = mapping.posting_in
    calls = {"n": 0}

    def flaky(raw, adapter):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        return real(raw, adapter)

    monkeypatch.setattr(ingest, "posting_in", flaky)
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    assert len(requirements_of(owner.agency_id)) == vendor_emails.expected_postings() - 1


def test_a_full_batch_of_failing_postings_doesnt_hold_back_the_rest(
    client, owner, providers, monkeypatch, admin_engine
):
    monkeypatch.setattr(ingest, "queue", lambda db, agency_id: None)
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    raw = postings(client, owner)["items"]
    keep = raw[-1]["id"]
    # The good one sorts last, behind a batch of 2 that always fails.
    execute_as_owner(
        admin_engine,
        "UPDATE raw_postings SET fetched_at = now() + interval '1 day' WHERE id = :id",
        id=keep,
    )
    real = ingest.posting_in

    def only_keep_succeeds(raw_posting, adapter):
        if str(raw_posting.id) != keep:
            raise RuntimeError("bad posting")
        return real(raw_posting, adapter)

    monkeypatch.setattr(ingest, "posting_in", only_keep_succeeds)
    agency_id = uuid.UUID(owner.agency_id)
    # Each batch of 2 fails and is set aside, so the good one comes through within a few batches.
    created = 0
    for _ in range(len(raw)):
        created += ingest.ingest_pending(agency_id, limit=2).created
        if created:
            break
    assert created == 1
    assert {str(job.raw_posting_id) for job in requirements_of(owner.agency_id)} == {keep}
