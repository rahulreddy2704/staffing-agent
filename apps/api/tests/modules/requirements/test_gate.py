"""BS8 gate through the database: observe and enforce, the 1,000-posting fixture, the empty bench,
the text purge and decision TTL, the settings endpoint, and the source health breakdown.

Postings are written straight to raw_postings (the sources' fetching is tested elsewhere); the
requirements they make go through the real intake, with the parse spied so no model is called.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.jobs.models import JobOrder
from app.modules.requirements import gate, ingest
from app.modules.requirements.models import GateDecision
from app.modules.sources.models import (
    RawPosting,
    RunStatus,
    RunTrigger,
    SourceDailyStats,
    SourceRun,
)
from tests.modules.bench.helpers import put_on_bench
from tests.modules.matching.helpers import add_candidate
from tests.modules.sources.helpers import create_source, email_source
from tests.support import API, activity_rows, signup

BENCH_SKILLS = ["Java", "Spring Boot", "Kafka", "Docker"]
FIT_TERMS = "Tax Terms: C2C"
W2_TERMS = "Tax Terms: W2 only"
THIRD_PARTY_TERMS = "No third party. Tax Terms: C2C"
ORIGINAL = "Charlotte, NC"


@dataclass(frozen=True)
class Spec:
    kind: str  # the expected outcome: fit, duplicate, stale, w2_only, ...
    title: str
    client: str
    location: str
    skills: tuple[str, ...]
    terms: str
    posted_at: datetime


def body(spec: Spec) -> str:
    return "\n".join(
        [
            f"Subject: {spec.title} - {spec.location}",
            "",
            f"Job Title: {spec.title}",
            f"Location: {spec.location}",
            f"End Client: {spec.client}",
            spec.terms,
            "Required skills: " + ", ".join(spec.skills) + ".",
            "Please share resumes to recruiter@rivulettech.example",
            "",
            "Thanks & Regards,",
            "Srikanth Bollu",
            "Rivulet Tech Solutions",
        ]
    )


def fit_spec(i: int, *, kind: str = "fit", **overrides) -> Spec:
    base = dict(
        kind=kind,
        title="Java Developer",
        client=f"Harrowgate Client {i:03d}",
        location=ORIGINAL,
        skills=("Java", "Kafka"),
        terms=FIT_TERMS,
        posted_at=NOW - timedelta(hours=2),
    )
    base.update(overrides)
    return Spec(**base)


NOW = datetime.now(UTC)
EXPECTED_BLOCKED = {
    "duplicate": 150,
    "stale": 150,
    "w2_only": 100,
    "no_third_party": 100,
    "not_us": 100,
    "no_bench_fit": 150,
}


def thousand_specs() -> list[Spec]:
    """250 fitting postings, then 750 that must not pass: duplicates follow the fitting postings
    they copy, so each one is judged after its original."""
    specs = [fit_spec(i) for i in range(250)]
    specs += [fit_spec(i % 250, kind="duplicate") for i in range(150)]
    specs += [
        fit_spec(i, kind="stale", client=f"Stale Client {i:03d}", posted_at=NOW - timedelta(days=5))
        for i in range(150)
    ]
    specs += [
        fit_spec(i, kind="w2_only", client=f"W2 Client {i:03d}", terms=W2_TERMS) for i in range(100)
    ]
    specs += [
        fit_spec(i, kind="no_third_party", client=f"Third Client {i:03d}", terms=THIRD_PARTY_TERMS)
        for i in range(100)
    ]
    specs += [
        fit_spec(
            i,
            kind="no_bench_fit",
            client=f"Legacy Client {i:03d}",
            skills=("Epic", "ICU"),  # in the skill vocabulary; the gate can't judge unknown skills
        )
        for i in range(150)
    ]
    specs += [
        fit_spec(i, kind="not_us", client=f"India Client {i:03d}", location="Bangalore, India")
        for i in range(100)
    ]
    return specs


@pytest.fixture
def owner(client):
    return signup(client)


@pytest.fixture
def source(client, owner):
    return create_source(client, owner, email_source())


@pytest.fixture
def spy_parse(monkeypatch):
    """Record every requirement sent to the AI parse; the parse itself doesn't run."""
    from app.modules.jobs import service as jobs

    queued: list[uuid.UUID] = []
    monkeypatch.setattr(jobs, "enqueue_parse", lambda db, agency_id, job_id: queued.append(job_id))
    return queued


def add_bench(client, owner) -> None:
    candidate = add_candidate(
        owner, "Asha Rao", skills=BENCH_SKILLS, years=6, city=None, state=None
    )
    put_on_bench(client, owner, candidate)


def seed(agency_id: str, source_id: str, specs: list[Spec]) -> None:
    """Write postings (and the run they came from) into raw_postings, in list order."""
    base = NOW - timedelta(hours=3)
    run_id = uuid.uuid4()
    with tenant_session(uuid.UUID(agency_id)) as db:
        db.add(
            SourceRun(
                id=run_id,
                agency_id=uuid.UUID(agency_id),
                source_id=uuid.UUID(source_id),
                trigger=RunTrigger.MANUAL,
                status=RunStatus.SUCCEEDED,
                started_at=base,
                finished_at=base,
            )
        )
        for n, spec in enumerate(specs):
            db.add(
                RawPosting(
                    id=uuid.uuid4(),
                    agency_id=uuid.UUID(agency_id),
                    source_id=uuid.UUID(source_id),
                    run_id=run_id,
                    external_id=f"ext-{n}",
                    body=body(spec),
                    title=spec.title,
                    location_text=spec.location,
                    posted_at=spec.posted_at,
                    fetched_at=base + timedelta(seconds=n),
                    content_hash=uuid.uuid4().hex,
                    raw={},
                )
            )
        log_activity(
            db,
            actor=Actor.system(),
            action="source.postings_seeded",
            entity_type="source",
            entity_id=uuid.UUID(source_id),
        )
        db.commit()


def ingest_all(agency_id: str) -> None:
    for _ in range(50):  # a guard: each batch either makes or screens out postings
        result = ingest.ingest_pending(uuid.UUID(agency_id))
        if not result.remaining:
            return
    raise AssertionError("the intake did not finish")


def decisions(agency_id: str) -> dict[str, GateDecision]:
    with tenant_session(uuid.UUID(agency_id)) as db:
        rows = db.scalars(select(GateDecision)).all()
        return {str(row.raw_posting_id): row for row in rows}


def raw_rows(agency_id: str) -> list[RawPosting]:
    with tenant_session(uuid.UUID(agency_id)) as db:
        return list(db.scalars(select(RawPosting).order_by(RawPosting.fetched_at)))


def requirements(agency_id: str) -> list[JobOrder]:
    with tenant_session(uuid.UUID(agency_id)) as db:
        return list(db.scalars(select(JobOrder).where(JobOrder.raw_posting_id.is_not(None))))


def set_mode(client, owner, mode: str) -> None:
    response = client.patch(
        f"{API}/requirements/gate/settings", json={"mode": mode}, headers=owner.headers
    )
    assert response.status_code == 200, response.text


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
