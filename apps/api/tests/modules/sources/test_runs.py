"""Source runs end to end: fetch, store, skip repeats, record, back off, and the scheduler."""

import dataclasses
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.core.tenancy import cross_tenant_lookup_all, tenant_session
from app.modules.integrations.errors import CredentialsRejectedError
from app.modules.integrations.file_storage import get_file_storage
from app.modules.sources import runner
from app.modules.sources.models import RunTrigger, Source
from tests.modules.sources import vendor_emails
from tests.modules.sources.helpers import (
    UNAVAILABLE,
    create_source,
    dice_item,
    dice_source,
    email_source,
    get_source,
    postings,
    run_now,
)
from tests.support import API, actions, execute_as_owner, signup


def _runs(client, account, source_id):
    response = client.get(f"{API}/sources/{source_id}/runs", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _allow_rerun(admin_engine, source_id: str) -> None:
    """Move the last run back past the manual cooldown."""
    execute_as_owner(
        admin_engine,
        "UPDATE sources SET last_run_at = now() - interval '1 hour' WHERE id = :id",
        id=source_id,
    )


def test_the_email_adapter_imports_the_test_inbox_and_splits_multi_requirement_emails(
    client, providers
):
    owner = signup(client)
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])

    found = postings(client, owner)
    assert found["total"] == vendor_emails.expected_postings()
    by_title = {item["title"] for item in found["items"]}
    for case in vendor_emails.CASES:
        for title in case.titles:
            if title:
                assert title in by_title, (case.name, title)
    [run] = _runs(client, owner, source["id"])
    assert run["status"] == "succeeded" and run["trigger"] == "manual"
    assert run["created_count"] == vendor_emails.expected_postings()
    assert run["skipped_count"] == 3
    assert run["details"]["split_emails"] >= 12


def test_re_running_a_source_creates_no_duplicate_raw_postings(client, providers, admin_engine):
    owner = signup(client)
    box = providers.mailbox()
    box.load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    first = postings(client, owner)["total"]

    # The cursor is lost (as if the server renumbered the folder): everything is read again.
    execute_as_owner(
        admin_engine, "UPDATE sources SET cursor = '{}' WHERE id = :id", id=source["id"]
    )
    _allow_rerun(admin_engine, source["id"])
    run_now(client, owner, source["id"])
    assert postings(client, owner)["total"] == first
    latest = _runs(client, owner, source["id"])[0]
    assert latest["created_count"] == 0
    assert latest["duplicate_count"] == first


def test_a_vendor_resending_the_same_requirement_is_skipped_but_another_vendor_is_kept(
    client, providers, admin_engine
):
    owner = signup(client)
    box = providers.mailbox()
    case = next(c for c in vendor_emails.CASES if c.name == "single_labelled")
    box.add(vendor_emails.build(case, 0))
    box.add(vendor_emails.build(case, 1))  # a new Message-ID, the same text
    other = dataclasses.replace(case, sender="Ann <ann@othervendor.example.com>")
    box.add(vendor_emails.build(other, 2))
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    found = postings(client, owner)["items"]
    assert sorted(item["sender_email"] for item in found) == [
        "ann@othervendor.example.com",
        "priya@brightpath-it.example.com",
    ]


def test_board_postings_seen_again_only_update_last_seen(
    client, providers, admin_engine, allowlist
):
    owner = signup(client)
    allowlist(owner.agency_id)
    providers.apify.items = {"Java Developer": [dice_item("d-1", "Java Developer")]}
    source = create_source(client, owner, dice_source())
    run_now(client, owner, source["id"])
    [first] = postings(client, owner)["items"]
    # The vendor edits the posting: same Dice id, new text. Still one row.
    providers.apify.items["Java Developer"] = [
        dice_item("d-1", "Java Developer", description="Updated text")
    ]
    _allow_rerun(admin_engine, source["id"])
    run_now(client, owner, source["id"])
    [again] = postings(client, owner)["items"]
    assert again["id"] == first["id"]
    assert again["last_seen_at"] > first["last_seen_at"]
    assert providers.apify.tokens == ["apify-token", "apify-token"]


def test_a_failing_source_shows_its_error_and_does_not_stop_the_others(
    client, providers, admin_engine, allowlist
):
    owner = signup(client)
    allowlist(owner.agency_id)
    providers.mailbox().error = UNAVAILABLE
    providers.apify.items = {"Java Developer": [dice_item("d-1", "Java Developer")]}
    broken = create_source(client, owner, email_source())
    working = create_source(client, owner, dice_source())

    assert runner.dispatch_due() == 2

    failed = get_source(client, owner, broken["id"])
    assert failed["last_status"] == "failed"
    assert failed["last_error"] == UNAVAILABLE.message
    assert failed["consecutive_failures"] == 1
    assert failed["last_run"]["error"] == UNAVAILABLE.message
    ok = get_source(client, owner, working["id"])
    assert ok["last_status"] == "succeeded" and ok["posting_count"] == 1
    assert "source.failed" in actions(admin_engine, owner.agency_id)
    assert "source.ran" in actions(admin_engine, owner.agency_id)


def test_failures_in_a_row_back_off_and_a_success_resets(client, providers, admin_engine):
    owner = signup(client)
    box = providers.mailbox()
    box.error = UNAVAILABLE
    source = create_source(client, owner, email_source(schedule_minutes=60))
    agency, source_id = uuid.UUID(owner.agency_id), uuid.UUID(source["id"])
    waits = []
    for _ in range(3):
        runner.run_source(agency, source_id, trigger=RunTrigger.MANUAL)
        with tenant_session(agency) as db:
            row = db.get(Source, source_id)
            assert row is not None and row.next_run_at and row.last_run_at
            waits.append(round((row.next_run_at - row.last_run_at).total_seconds() / 3600))
    assert waits == [1, 2, 4]
    box.error = None
    runner.run_source(agency, source_id, trigger=RunTrigger.MANUAL)
    healed = get_source(client, owner, source["id"])
    assert healed["consecutive_failures"] == 0 and healed["last_error"] is None


def test_backoff_is_capped_at_a_day():
    source = Source(schedule_minutes=720, consecutive_failures=9)
    assert runner.backoff(source) == timedelta(hours=24)


def test_a_rejected_password_is_reported_as_it_is(client, providers):
    owner = signup(client)
    providers.mailbox().error = CredentialsRejectedError("The mail server rejected the password.")
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    assert get_source(client, owner, source["id"])["last_error"] == (
        "The mail server rejected the password."
    )


def test_an_unexpected_error_is_logged_not_shown(client, providers, monkeypatch):
    owner = signup(client)
    source = create_source(client, owner, email_source())

    def boom(*args, **kwargs):
        raise KeyError("internal detail")

    monkeypatch.setattr("app.modules.integrations.imap_mailbox.connect", boom)
    run_now(client, owner, source["id"])
    error = get_source(client, owner, source["id"])["last_error"]
    assert "worker log" in error and "internal detail" not in error


def test_the_scheduler_runs_only_enabled_due_sources(client, providers, admin_engine):
    owner = signup(client)
    due = create_source(client, owner, email_source(name="Due"))
    later = create_source(client, owner, email_source(name="Later"))
    off = create_source(client, owner, email_source(name="Off", enabled=False, secret=None))
    execute_as_owner(
        admin_engine,
        "UPDATE sources SET next_run_at = now() + interval '1 hour' WHERE id = :id",
        id=later["id"],
    )
    assert runner.dispatch_due() == 1
    assert get_source(client, owner, due["id"])["last_run_at"] is not None
    assert get_source(client, owner, later["id"])["last_run_at"] is None
    assert get_source(client, owner, off["id"])["last_run_at"] is None
    assert runner.dispatch_due() == 0  # the run moved next_run_at forward


def test_the_due_lookup_spans_agencies_and_returns_ids_only(client, providers):
    a = signup(client, agency_name="Agency A")
    b = signup(client, agency_name="Agency B")
    create_source(client, a, email_source())
    create_source(client, b, email_source())
    rows = cross_tenant_lookup_all("lookup_due_sources", datetime.now(UTC), 10)
    assert {str(row.agency_id) for row in rows} == {a.agency_id, b.agency_id}
    assert rows[0]._fields == ("agency_id", "source_id")
    assert cross_tenant_lookup_all("lookup_due_sources", datetime.now(UTC), 1)[0] in rows


def test_a_scheduled_run_skips_a_source_that_is_not_due(client, providers, admin_engine):
    owner = signup(client)
    source = create_source(client, owner, email_source())
    execute_as_owner(
        admin_engine, "UPDATE sources SET enabled = false WHERE id = :id", id=source["id"]
    )
    outcome = runner.run_source(
        uuid.UUID(owner.agency_id), uuid.UUID(source["id"]), trigger=RunTrigger.SCHEDULE
    )
    assert outcome is runner.RunOutcome.NOT_DUE


def test_a_source_already_running_is_not_run_twice(client, providers):
    owner = signup(client)
    source = create_source(client, owner, email_source())
    source_id = uuid.UUID(source["id"])
    with runner.source_lock(source_id) as taken:
        assert taken
        outcome = runner.run_source(
            uuid.UUID(owner.agency_id), source_id, trigger=RunTrigger.MANUAL
        )
        assert outcome is runner.RunOutcome.BUSY
    with runner.source_lock(source_id) as taken:
        assert taken  # released


def test_a_deleted_source_run_is_a_no_op(client):
    owner = signup(client)
    outcome = runner.run_source(uuid.UUID(owner.agency_id), uuid.uuid4(), trigger=RunTrigger.MANUAL)
    assert outcome is runner.RunOutcome.MISSING


def test_the_original_email_is_kept_in_file_storage(client, providers, admin_engine):
    owner = signup(client)
    case = next(c for c in vendor_emails.CASES if c.name == "fields_three")
    raw = vendor_emails.build(case, 0)
    providers.mailbox().add(raw)
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    with admin_engine.begin() as conn:
        keys = conn.execute(text("SELECT DISTINCT file_key FROM raw_postings")).scalars().all()
    assert len(keys) == 1
    assert keys[0].startswith(f"agencies/{owner.agency_id}/sources/{source['id']}/")
    assert get_file_storage().get(keys[0]) == raw


def test_a_run_writes_one_activity_not_one_per_posting(client, providers, admin_engine):
    owner = signup(client)
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    recorded = actions(admin_engine, owner.agency_id)
    assert recorded.count("source.ran") == 1


def test_manual_runs_have_a_short_cooldown(client, providers, admin_engine):
    owner = signup(client)
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    again = client.post(f"{API}/sources/{source['id']}/run", headers=owner.headers)
    assert again.status_code == 429
    _allow_rerun(admin_engine, source["id"])
    run_now(client, owner, source["id"])
