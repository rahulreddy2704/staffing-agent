"""ATS import, checkpoints, transaction isolation, and truthful connection tests."""

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text

from app.core.tenancy import tenant_session
from app.modules.ats import sync
from app.modules.ats.adapters.base import ATSRecord, PullResult
from app.modules.ats.adapters.bullhorn import Bullhorn
from app.modules.ats.adapters.ceipal import Ceipal
from app.modules.ats.adapters.fakes import FakeBullhorn
from app.modules.ats.adapters.jobdiva import JobDiva
from app.modules.ats.models import (
    AtsConnection,
    ATSExternalEntityType,
    AtsExternalLink,
    ATSProvider,
    AtsRun,
)
from app.modules.ats.tasks import run_ats_sync
from app.modules.candidates.models import Candidate, CandidateSource, CandidateStatus
from app.modules.jobs.models import JobOrder
from tests.support import API, signup


@pytest.fixture
def owner(client):
    return signup(client)


@pytest.fixture
def state(owner):
    agency_id = uuid.UUID(owner.agency_id)
    with tenant_session(agency_id) as db:
        connection = AtsConnection(provider=ATSProvider.BULLHORN, config={}, cursor={})
        db.add(connection)
        db.flush()
        run = AtsRun(
            connection_id=connection.id, started_at=datetime.now(UTC), finished_at=datetime.now(UTC)
        )
        db.add(run)
        db.flush()
        yield db, agency_id, connection, run


def test_sync_creates_real_records_and_is_idempotent(state, monkeypatch):
    db, agency, connection, run = state
    monkeypatch.setattr(sync, "build_adapter", lambda *args: FakeBullhorn({}))
    assert sync.sync_candidates(*state) == (2, {})
    assert sync.sync_jobs(*state) == (1, {})
    assert sync.sync_candidates(*state) == (0, {})
    assert sync.sync_jobs(*state) == (0, {})
    links = list(db.scalars(select(AtsExternalLink)))
    assert len(links) == 3
    for link in links:
        model = Candidate if link.entity_type == ATSExternalEntityType.CANDIDATE else JobOrder
        assert db.get(model, link.local_id) is not None
    assert db.scalar(select(func.count()).select_from(Candidate)) == 2
    assert db.scalar(select(JobOrder)).remote_type == "remote"


def test_candidate_dedup_keeps_edits_and_consent(state, monkeypatch):
    db, agency, connection, run = state
    candidate = Candidate(
        full_name="Alice Local",
        name_key="local alice",
        source=CandidateSource.CSV_IMPORT,
        emails=["alice@example.com"],
        skills=["SQL"],
        title="Recruiter title",
        edited_fields=["title"],
        email_opt_out=True,
        status=CandidateStatus.DO_NOT_USE,
    )
    db.add(candidate)
    db.flush()
    fields = {
        "full_name": "Alice Remote",
        "emails": ["ALICE@EXAMPLE.COM"],
        "title": "ATS title",
        "skills": ["Python"],
        "sms_opt_in": True,
        "email_opt_out": False,
        "status": "active",
    }
    adapter = FakeBullhorn({})
    monkeypatch.setattr(
        adapter, "pull_candidates", lambda *args: PullResult(candidates=[ATSRecord("one", fields)])
    )
    monkeypatch.setattr(sync, "build_adapter", lambda *args: adapter)
    assert sync.sync_candidates(*state) == (1, {})
    assert db.scalar(select(func.count()).select_from(Candidate)) == 1
    assert candidate.full_name == "Alice Remote"
    assert candidate.title == "Recruiter title"
    assert candidate.skills == ["SQL", "Python"]
    assert candidate.sms_opt_in is False
    assert candidate.email_opt_out is True
    assert candidate.status == CandidateStatus.DO_NOT_USE
    fields["title"] = "Changed again"
    fields["full_name"] = "Alice Updated"
    assert sync.sync_candidates(*state) == (1, {})
    assert candidate.full_name == "Alice Updated"
    assert candidate.title == "Recruiter title"


def test_repairs_placeholder_link_even_when_hash_matches(state, monkeypatch):
    db, agency, connection, run = state
    fields = {"title": "Engineer"}
    link = AtsExternalLink(
        connection_id=connection.id,
        provider=connection.provider,
        entity_type=ATSExternalEntityType.JOB,
        external_id="one",
        local_id=uuid.uuid4(),
        last_external_hash=sync._hash_fields(fields),
    )
    db.add(link)
    db.flush()
    adapter = FakeBullhorn({})
    monkeypatch.setattr(
        adapter, "pull_jobs", lambda *args: PullResult(jobs=[ATSRecord("one", fields)])
    )
    monkeypatch.setattr(sync, "build_adapter", lambda *args: adapter)
    assert sync.sync_jobs(*state) == (1, {})
    assert db.get(JobOrder, link.local_id).title == "Engineer"


def test_record_failure_rolls_back_only_that_record_and_retains_cursor(state, monkeypatch):
    db, agency, connection, run = state
    connection.cursor = {"jobs": {"page": 2}}
    adapter = FakeBullhorn({})
    monkeypatch.setattr(
        adapter,
        "pull_jobs",
        lambda *args: PullResult(
            jobs=[
                ATSRecord("invalid", {"title": "Bad", "pay_rate_min": 100, "pay_rate_max": 1}),
                ATSRecord("valid", {"title": "Good"}),
            ],
            next_cursor={"page": 3},
        ),
    )
    monkeypatch.setattr(sync, "build_adapter", lambda *args: adapter)
    count, errors = sync.sync_jobs(*state)
    assert count == 1
    assert errors == {"jobs": ["Record 1 rejected (DomainError)"]}
    assert run.error_count == 1
    assert connection.cursor == {"jobs": {"page": 2}}
    assert [j.title for j in db.scalars(select(JobOrder))] == ["Good"]
    assert [link.external_id for link in db.scalars(select(AtsExternalLink))] == ["valid"]


def test_pull_error_counts_and_cursor_streams_are_independent(state, monkeypatch):
    db, agency, connection, run = state
    connection.cursor = {"candidates": {"page": 2}, "jobs": {"page": 8}}
    adapter = FakeBullhorn({})
    seen = []

    def candidates(since, cursor):
        seen.append(cursor)
        return PullResult(next_cursor={"page": 3})

    def jobs(since, cursor):
        seen.append(cursor)
        return PullResult(error="credential=do-not-expose")

    monkeypatch.setattr(adapter, "pull_candidates", candidates)
    monkeypatch.setattr(adapter, "pull_jobs", jobs)
    monkeypatch.setattr(sync, "build_adapter", lambda *args: adapter)
    assert sync.sync_candidates(*state) == (0, {})
    assert sync.sync_jobs(*state) == (0, {"pull": ["Provider reported a pull failure"]})
    assert run.error_count == 1
    assert seen == [{"page": 2}, {"page": 8}]
    assert connection.cursor == {"candidates": {"page": 3}, "jobs": {"page": 8}}


@pytest.mark.parametrize("adapter", [Bullhorn, Ceipal, JobDiva])
def test_live_adapter_cannot_claim_connectivity(adapter):
    provider = adapter({}, secret="configured-but-not-verified")
    ok, message = provider.health_check()
    assert ok is False
    assert "not implemented" in message
    assert not any(provider.capabilities.values())


def test_sync_lock_is_nonblocking_and_released(owner):
    agency, connection = owner.agency_id, str(uuid.uuid4())
    key = f"ats:{agency}:{connection}"
    with tenant_session(uuid.UUID(agency)) as holder:
        holder.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key}
        )
        assert run_ats_sync.run(agency, connection) == {
            "status": "skipped",
            "reason": "sync already in progress",
        }
    assert run_ats_sync.run(agency, connection) == {
        "status": "skipped",
        "reason": "connection not connected",
    }
    with tenant_session(uuid.UUID(agency)) as checker:
        assert (
            checker.scalar(
                text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key}
            )
            is True
        )


def test_connection_lifecycle_persists_and_run_imports(client, owner, monkeypatch):
    monkeypatch.setattr(
        "app.modules.ats.tasks.run_ats_sync",
        SimpleNamespace(delay=lambda *_: None),
    )
    response = client.post(
        f"{API}/ats/connections",
        headers=owner.headers,
        json={"provider": "bullhorn", "secret": "test"},
    )
    assert response.status_code == 201
    connection_id = response.json()["id"]
    path = f"{API}/ats/connections/{connection_id}"
    assert client.get(path, headers=owner.headers).status_code == 200
    duplicate = client.post(
        f"{API}/ats/connections", headers=owner.headers, json={"provider": "bullhorn"}
    )
    assert duplicate.status_code == 409
    assert client.post(path + "/test", headers=owner.headers).json()["ok"] is True
    response = client.post(path + "/run", headers=owner.headers)
    assert response.status_code == 202
    assert run_ats_sync.run(owner.agency_id, connection_id)["status"] == "completed"
    runs = client.get(path + "/runs", headers=owner.headers).json()["items"]
    assert len(runs) == 1
    assert runs[0]["pulled_count"] == 3
    assert runs[0]["error_count"] == 0
    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        assert db.scalar(select(func.count()).select_from(Candidate)) == 2
        assert db.scalar(select(func.count()).select_from(JobOrder)) == 1
    assert client.delete(path, headers=owner.headers).status_code == 204
    assert client.get(path, headers=owner.headers).status_code == 404
    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        assert db.scalar(select(func.count()).select_from(Candidate)) == 2
        assert db.scalar(select(func.count()).select_from(AtsExternalLink)) == 0
        assert db.scalar(select(func.count()).select_from(AtsRun)) == 0
