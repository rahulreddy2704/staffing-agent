"""The pull summary above the source list: running, failing and paused feeds, and pull times."""

from tests.modules.sources import vendor_emails
from tests.modules.sources.helpers import create_source, dice_source, email_source, run_now
from tests.support import API, execute_as_owner, signup


def summary(client, account):
    response = client.get(f"{API}/sources/summary", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_an_agency_with_no_sources_has_nothing_to_report(client):
    owner = signup(client)
    assert summary(client, owner) == {
        "running": 0,
        "failing": 0,
        "paused": 0,
        "last_pull_at": None,
        "next_pull_at": None,
        "new_this_hour": 0,
        "gate": [],
        "gate_mode": "observe",
        "bench_empty": True,
    }


def test_a_pull_is_counted_with_its_next_run_and_new_postings(client, providers):
    owner = signup(client)
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])

    found = summary(client, owner)
    assert (found["running"], found["failing"], found["paused"]) == (1, 0, 0)
    assert found["last_pull_at"] and found["next_pull_at"]
    assert found["new_this_hour"] == vendor_emails.expected_postings()


def test_failing_and_paused_feeds_are_counted_apart(client, providers, admin_engine):
    owner = signup(client)
    providers.mailbox().load_fixtures()
    failing = create_source(client, owner, email_source())
    create_source(client, owner, dice_source(enabled=False))
    execute_as_owner(
        admin_engine,
        "UPDATE sources SET last_status = 'failed' WHERE id = :id",
        id=failing["id"],
    )

    found = summary(client, owner)
    assert (found["running"], found["failing"], found["paused"]) == (0, 1, 1)
