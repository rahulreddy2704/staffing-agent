"""Done when: the recruiter's top-5 picks appear in the system's top 10 at least 70% of the time.

C3's evaluation set (tests/fixtures/matching: 10 jobs, 220 people, the reviewer's top 5 per job)
run through BS3's bench path: the jobs are external requirements and every person is a bench
consultant being marketed. The bench path scores the whole marketable bench after the bench
filters (no retrieval cut-off), so this checks the ranking, not just the search. Rules ranking
with fake vectors; the AI-ranked version waits on Claude credits (scripts/eval_matching.py).
"""

import uuid

from sqlalchemy import select

from app.core.security import Role
from app.core.tenancy import TenantContext, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import BenchStatus, Candidate
from app.modules.jobs import service as jobs
from app.modules.jobs.models import ApplyMethod, JobKind
from app.modules.jobs.schemas import JobCreateIn
from tests.modules.matching.fixture_set import TARGET, _read, evaluate, load_candidates
from tests.support import signup


def _onto_the_bench(agency_id: uuid.UUID) -> None:
    with tenant_session(agency_id) as db:
        for candidate in db.scalars(select(Candidate)):
            candidate.is_bench, candidate.bench_status = True, BenchStatus.MARKETING
            candidate.bench_since = candidate.created_at.date()
        log_activity(
            db,
            actor=Actor.system(),
            action="bench.bulk_added",
            entity_type="agency",
            entity_id=agency_id,
            metadata={"via": "bench_eval"},
        )
        db.commit()


def _requirements(agency_id: uuid.UUID, owner_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """The 10 jobs as external requirements, activated (activation runs bench matching)."""
    ids: dict[str, uuid.UUID] = {}
    for spec in _read("jobs.json"):
        body = {k: v for k, v in spec.items() if k not in ("key", "description")}
        body["description_raw"] = spec["description"]
        with tenant_session(agency_id) as db:
            tenant = TenantContext(db=db, agency_id=agency_id, user_id=owner_id, role=Role.OWNER)
            job = jobs.create_manual(tenant, JobCreateIn.model_validate(body))
            job.kind, job.apply_method = JobKind.EXTERNAL_REQUIREMENT, ApplyMethod.UNKNOWN
            log_activity(
                db,
                actor=Actor.system(),
                action="job.updated",
                entity_type="job",
                entity_id=job.id,
                metadata={"via": "bench_eval"},
            )
            db.commit()
            jobs.activate_job(tenant, job.id)
            ids[spec["key"]] = job.id
    return ids


def test_the_reviewers_picks_rank_in_the_benchs_top_10(client):
    owner = signup(client)
    agency_id, owner_id = uuid.UUID(owner.agency_id), uuid.UUID(owner.user_id)
    keys = load_candidates(agency_id, embed=True)
    _onto_the_bench(agency_id)

    report = evaluate(agency_id, _requirements(agency_id, owner_id), keys)

    lines = [
        f"{job.key} {job.title}: {job.hits}/{len(job.picks)} picks in the top 10, ranks {job.ranks}"
        for job in report.jobs
    ]
    assert len(report.jobs) == 10
    assert all(job.ranker == "rules" for job in report.jobs)
    assert report.recall >= TARGET, "\n".join(lines)
    print(f"\nbench path: {report.hits}/{report.picks} picks in the top 10\n" + "\n".join(lines))
