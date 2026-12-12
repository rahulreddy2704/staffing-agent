"""BS8 gate through the database: observe and enforce, the 1,000-posting fixture, the empty bench,
the text purge and decision TTL. Helpers and fixtures: gate_support.py."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.requirements import gate
from app.modules.sources.models import (
    RawPosting,
    SourceDailyStats,
)
from tests.modules.requirements.gate_support import (
    EXPECTED_BLOCKED,
    NOW,
    W2_TERMS,
    add_bench,
    decisions,
    fit_spec,
    ingest_all,
    raw_rows,
    requirements,
    seed,
    set_mode,
    thousand_specs,
)
from tests.support import API, activity_rows


def test_observe_is_the_default_and_blocks_nothing(client, owner, source, spy_parse, admin_engine):
    add_bench(client, owner)
    specs = [
        fit_spec(0),
        fit_spec(1, kind="stale", posted_at=NOW - timedelta(days=5)),
        fit_spec(2, kind="w2_only", terms=W2_TERMS),
        fit_spec(3, kind="no_bench_fit", skills=("Epic",)),
    ]
    seed(owner.agency_id, source["id"], specs)

    ingest_all(owner.agency_id)

    assert len(requirements(owner.agency_id)) == len(specs)  # every posting goes on, as before
    gate_rows = decisions(owner.agency_id)
    assert {row.status for row in gate_rows.values()} == {"observed"}
    assert {row.reason for row in gate_rows.values()} == {"stale", "w2_only", "no_bench_fit"}
    assert all(row.mode == "observe" for row in gate_rows.values())
    assert all(raw.text_cleared_at is None and raw.body for raw in raw_rows(owner.agency_id))
    actions = [row["action"] for row in activity_rows(admin_engine, owner.agency_id)]
    assert "requirement.gate" in actions


def test_enforce_blocks_at_the_gate_and_only_fitting_postings_reach_the_parse(
    client, owner, source, spy_parse, admin_engine, monkeypatch
):
    add_bench(client, owner)
    set_mode(client, owner, "enforce")
    specs = thousand_specs()
    seed(owner.agency_id, source["id"], specs)

    ingest_all(owner.agency_id)

    made = requirements(owner.agency_id)
    assert len(made) == 250
    assert len(spy_parse) == 250, "rejected postings must not reach the AI parse"
    assert {job.id for job in made} == set(spy_parse)
    with admin_engine.begin() as conn:  # no model call is audited for a blocked posting
        ai_calls = conn.execute(
            text("SELECT count(*) FROM ai_calls WHERE agency_id = :agency_id"),
            {"agency_id": owner.agency_id},
        ).scalar()
    assert ai_calls == 0

    raws = raw_rows(owner.agency_id)
    kinds = {str(raw.id): spec.kind for raw, spec in zip(raws, specs, strict=True)}
    gate_rows = decisions(owner.agency_id)
    assert len(gate_rows) == 750
    reasons: dict[str, int] = {}
    for row in gate_rows.values():
        reasons[row.reason] = reasons.get(row.reason, 0) + 1
    assert reasons == EXPECTED_BLOCKED

    for raw in raws:
        kind = kinds[str(raw.id)]
        if kind == "fit":
            assert raw.text_cleared_at is None and raw.body
        elif kind == "no_bench_fit":
            assert raw.text_cleared_at is None and raw.body  # kept for the 72 h re-check
        else:
            assert raw.text_cleared_at is not None
            assert raw.body == "" and raw.title is None and raw.location_text is None
            assert raw.raw == {}

    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        stats = db.scalars(select(SourceDailyStats)).all()
    assert sum(row.evaluated for row in stats) == 1000
    assert sum(row.passed for row in stats) == 250
    merged: dict[str, int] = {}
    for row in stats:
        for reason, count in row.rejected.items():
            merged[reason] = merged.get(reason, 0) + count
    assert merged == EXPECTED_BLOCKED

    summary = client.get(f"{API}/sources/summary", headers=owner.headers).json()
    assert summary["gate_mode"] == "enforce"
    breakdown = summary["gate"][0]
    assert (breakdown["evaluated"], breakdown["passed"]) == (1000, 250)
    assert breakdown["rejected"] == EXPECTED_BLOCKED


def test_an_empty_bench_holds_postings_and_says_so(client, owner, source, spy_parse):
    set_mode(client, owner, "enforce")
    seed(
        owner.agency_id,
        source["id"],
        [fit_spec(0), fit_spec(1), fit_spec(2, kind="stale", posted_at=NOW - timedelta(days=5))],
    )

    ingest_all(owner.agency_id)

    assert requirements(owner.agency_id) == []
    assert spy_parse == []
    gate_rows = decisions(owner.agency_id)
    held = [row for row in gate_rows.values() if row.reason == "empty_bench"]
    assert len(held) == 2 and all(row.status == "held" for row in held)
    assert {row.status for row in gate_rows.values() if row.reason == "stale"} == {"rejected"}
    summary = client.get(f"{API}/sources/summary", headers=owner.headers).json()
    assert summary["gate"][0]["rejected"] == {"empty_bench": 2, "stale": 1}


def test_held_and_bench_fit_text_is_cleared_after_72_hours_and_decisions_expire(
    client, owner, source, spy_parse
):
    add_bench(client, owner)
    set_mode(client, owner, "enforce")
    seed(
        owner.agency_id,
        source["id"],
        [fit_spec(0, kind="no_bench_fit", skills=("Epic",))],
    )
    ingest_all(owner.agency_id)
    (raw,) = raw_rows(owner.agency_id)
    assert raw.body and raw.text_cleared_at is None

    gate.purge(uuid.UUID(owner.agency_id), now=NOW + timedelta(hours=1))
    (raw,) = raw_rows(owner.agency_id)
    assert raw.body and raw.text_cleared_at is None, "not yet 72 hours old"

    gate.purge(uuid.UUID(owner.agency_id), now=datetime.now(UTC) + timedelta(hours=73))
    (raw,) = raw_rows(owner.agency_id)
    assert raw.body == "" and raw.text_cleared_at is not None
    assert len(decisions(owner.agency_id)) == 1, "the decision record stays until its TTL"

    gate.purge(uuid.UUID(owner.agency_id), now=datetime.now(UTC) + timedelta(days=8))
    assert decisions(owner.agency_id) == {}


def test_a_cleared_posting_never_becomes_a_requirement_later(client, owner, source, spy_parse):
    set_mode(client, owner, "enforce")  # empty bench: stale postings are rejected, not held
    seed(
        owner.agency_id,
        source["id"],
        [fit_spec(0, kind="stale", posted_at=NOW - timedelta(days=5))],
    )
    ingest_all(owner.agency_id)
    gate.purge(uuid.UUID(owner.agency_id), now=datetime.now(UTC) + timedelta(days=8))
    ingest_all(owner.agency_id)
    assert requirements(owner.agency_id) == []
    assert spy_parse == []


def test_the_gate_deletes_attachments_of_postings_it_clears(
    client, owner, source, spy_parse, monkeypatch
):
    deleted: list[str] = []

    class Storage:
        def delete(self, key: str) -> None:
            deleted.append(key)

    monkeypatch.setattr(gate, "get_file_storage", lambda: Storage())
    set_mode(client, owner, "enforce")
    seed(
        owner.agency_id,
        source["id"],
        [fit_spec(0, kind="stale", posted_at=NOW - timedelta(days=5))],
    )
    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        raw = db.scalars(select(RawPosting)).one()
        raw.file_key = "attachments/stale.eml"
        log_activity(
            db,
            actor=Actor.system(),
            action="source.attachment_stored",
            entity_type="raw_posting",
            entity_id=raw.id,
        )
        db.commit()

    ingest_all(owner.agency_id)

    assert deleted == ["attachments/stale.eml"]
    (raw,) = raw_rows(owner.agency_id)
    assert raw.file_key is None
