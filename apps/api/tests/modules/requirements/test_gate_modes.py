"""BS8 gate modes and settings through the database: the mode switch per agency, settings
validation and audit, the signed-in requirement, the empty-bench banner and the BS8b
re-check. Helpers and fixtures: gate_support.py."""

import uuid
from datetime import timedelta

from sqlalchemy import text

from app.modules.requirements import gate
from tests.modules.requirements.gate_support import (
    NOW,
    add_bench,
    decisions,
    fit_spec,
    ingest_all,
    raw_rows,
    requirements,
    seed,
    set_mode,
)
from tests.modules.sources.helpers import create_source, email_source
from tests.support import API, activity_rows, signup


def test_modes_are_per_agency(client, owner, source, spy_parse, admin_engine):
    other = signup(client, agency_name="Other Staffing")
    other_source = create_source(client, other, email_source())
    set_mode(client, owner, "enforce")  # only this agency
    seed(
        owner.agency_id,
        source["id"],
        [fit_spec(0, kind="stale", posted_at=NOW - timedelta(days=5))],
    )
    seed(
        other.agency_id,
        other_source["id"],
        [fit_spec(1, kind="stale", posted_at=NOW - timedelta(days=5))],
    )

    ingest_all(owner.agency_id)
    ingest_all(other.agency_id)

    assert {row.mode for row in decisions(owner.agency_id).values()} == {"enforce"}
    assert {row.mode for row in decisions(other.agency_id).values()} == {"observe"}
    assert {row.status for row in decisions(other.agency_id).values()} == {"observed"}
    assert (
        client.get(f"{API}/requirements/gate/settings", headers=other.headers).json()["mode"]
        == "observe"
    )


def test_settings_are_validated_and_logged(client, owner, admin_engine):
    response = client.patch(
        f"{API}/requirements/gate/settings",
        json={"mode": "block-everything"},
        headers=owner.headers,
    )
    assert response.status_code == 422

    response = client.patch(
        f"{API}/requirements/gate/settings",
        json={"max_age_hours": 500},
        headers=owner.headers,
    )
    assert response.status_code == 422

    set_mode(client, owner, "enforce")
    body = client.get(f"{API}/requirements/gate/settings", headers=owner.headers).json()
    assert body == {
        "mode": "enforce",
        "max_age_hours": 72,
        "skill_overlap_pct": 50,
        "hold_on_empty_bench": True,
    }
    changed = [
        row
        for row in activity_rows(admin_engine, owner.agency_id)
        if row["action"] == "requirement.gate_settings_changed"
    ]
    assert changed and changed[0]["metadata"]["after"]["mode"] == "enforce"


def test_changing_the_gate_settings_needs_a_signed_in_user(client, owner):
    client.cookies.clear()
    response = client.patch(f"{API}/requirements/gate/settings", json={"mode": "enforce"})
    assert response.status_code == 401


def test_an_empty_bench_banner_shows_and_clears(client, owner, source, spy_parse):
    set_mode(client, owner, "enforce")
    assert client.get(f"{API}/sources/summary", headers=owner.headers).json()["bench_empty"]
    add_bench(client, owner)
    assert not client.get(f"{API}/sources/summary", headers=owner.headers).json()["bench_empty"]


def test_a_consultant_who_joins_releases_a_held_posting_inside_the_window(
    client, owner, source, spy_parse
):
    set_mode(client, owner, "enforce")
    seed(owner.agency_id, source["id"], [fit_spec(0)])
    ingest_all(owner.agency_id)
    assert requirements(owner.agency_id) == []
    assert {row.status for row in decisions(owner.agency_id).values()} == {"held"}

    add_bench(client, owner)  # the join queues a re-check; the intake makes the requirement
    ingest_all(owner.agency_id)

    assert len(requirements(owner.agency_id)) == 1
    assert decisions(owner.agency_id) == {}
    assert raw_rows(owner.agency_id)[0].text_cleared_at is None


def test_outside_the_window_a_held_posting_stays_out_and_loses_its_text(
    client, owner, source, spy_parse, admin_engine
):
    set_mode(client, owner, "enforce")
    seed(owner.agency_id, source["id"], [fit_spec(0)])
    ingest_all(owner.agency_id)
    with admin_engine.begin() as conn:  # age the decision past the 72 h hold
        conn.execute(
            text("UPDATE gate_decisions SET decided_at = decided_at - interval '73 hours'")
        )
    gate.purge(uuid.UUID(owner.agency_id))
    assert raw_rows(owner.agency_id)[0].body == ""

    add_bench(client, owner)
    ingest_all(owner.agency_id)

    assert requirements(owner.agency_id) == []
    raw = raw_rows(owner.agency_id)[0]
    assert raw.body == "" and raw.text_cleared_at is not None
