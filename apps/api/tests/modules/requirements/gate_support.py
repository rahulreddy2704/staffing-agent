"""Shared fixtures and helpers for the BS8 gate tests (test_gate.py, test_gate_modes.py)."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.jobs.models import JobOrder
from app.modules.requirements import ingest
from app.modules.requirements.models import GateDecision
from app.modules.sources.models import (
    RawPosting,
    RunStatus,
    RunTrigger,
    SourceRun,
)
from tests.modules.bench.helpers import put_on_bench
from tests.modules.matching.helpers import add_candidate
from tests.modules.sources.helpers import create_source, email_source
from tests.support import API, signup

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
