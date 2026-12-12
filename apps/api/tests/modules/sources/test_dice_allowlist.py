"""ADR 029: Dice runs only for agencies on APIFY_DICE_ALLOWED_AGENCY_IDS; refusals are recorded."""

import uuid

from app.core.config import get_settings
from tests.modules.sources.helpers import (
    create_source,
    dice_item,
    dice_source,
    get_source,
    postings,
    run_now,
)
from tests.support import activity_rows, signup


def _dice_run(client, providers, owner) -> dict:
    providers.apify.items = {"Java Developer": [dice_item("d-1", "Java Developer")]}
    source = create_source(client, owner, dice_source())
    run_now(client, owner, source["id"])
    return get_source(client, owner, source["id"])


def test_an_agency_off_the_allowlist_is_refused(client, providers, allowlist):
    allowlist(str(uuid.uuid4()))  # someone else is allowed
    owner = signup(client)
    refreshed = _dice_run(client, providers, owner)
    assert refreshed["last_status"] == "failed"
    assert refreshed["last_error"].startswith("Dice searches aren't enabled")
    assert providers.apify.calls == []  # no actor run was started
    assert postings(client, owner)["total"] == 0


def test_an_allowlisted_agency_can_fetch(client, providers, allowlist):
    owner = signup(client)
    other = str(uuid.uuid4())
    allowlist(f" {other} , {owner.agency_id} ")  # spaces and several ids are accepted
    refreshed = _dice_run(client, providers, owner)
    assert refreshed["last_status"] == "succeeded"
    assert len(providers.apify.calls) == 1
    assert postings(client, owner)["total"] == 1


def test_an_empty_allowlist_refuses_every_agency(client, providers, allowlist):
    allowlist("")  # empty in the environment means the default: nobody
    assert get_settings().apify_dice_allowed_agency_ids == []
    for name in ("Acme Staffing", "Beta Staffing"):
        owner = signup(client, agency_name=name)
        assert _dice_run(client, providers, owner)["last_status"] == "failed"
    assert providers.apify.calls == []


def test_the_refusal_writes_an_activity(client, providers, allowlist, admin_engine):
    allowlist(str(uuid.uuid4()))
    owner = signup(client)
    source = _dice_run(client, providers, owner)
    [row] = [
        r for r in activity_rows(admin_engine, owner.agency_id) if r["action"] == "source.failed"
    ]
    assert row["entity_type"] == "source" and row["entity_id"] == source["id"]
    assert row["metadata"]["error"] == source["last_error"]
    assert row["metadata"]["name"] == "Dice"
