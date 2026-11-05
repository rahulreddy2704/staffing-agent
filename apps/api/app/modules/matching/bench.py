"""Requirement -> consultants (BS3): an external requirement is matched against the bench only.

The pool is the consultants the agency is marketing (on the bench, bench status on_bench or
marketing, candidate status active), after the bench hard filters in matching/fit.py: visa,
tax terms, rate, remote/relocation and whether the requirement is still open. The same checks
rank each consultant's hotlist and fill BS4's checklist. A consultant already sent to the
requirement's end client, or to another vendor's posting of the same role, is left out too
(rule 18); one applied to this very requirement stays, so their match shows as applied.

A bench is tens to a few hundred people, so the whole marketable bench is filtered in Python
and every consultant who passes is scored: there's no retrieval cut-off to miss anyone.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.modules.candidates.models import (
    BenchStatus,
    Candidate,
    CandidateEmbedding,
    CandidateStatus,
)
from app.modules.jobs.models import JobOrder
from app.modules.matching import fit
from app.modules.matching.filters import FilterCounts, JobCriteria
from app.modules.matching.terms import ConsultantTerms
from app.modules.submissions.duplicates import end_client_key, sent_by_candidate

MARKETABLE = frozenset({BenchStatus.ON_BENCH, BenchStatus.MARKETING})
# "bench_status": on the bench but not being marketed (submitted, interviewing, paused, placed)
# or not an active candidate. "submitted": already sent to this end client or role (rule 18).
EXCLUSION_REASONS = ("bench_status", "submitted", *fit.CHECKS)


def is_marketable(candidate: Candidate) -> bool:
    return (
        candidate.is_bench
        and candidate.bench_status in MARKETABLE
        and candidate.status == CandidateStatus.ACTIVE
    )


def marketable_condition() -> ColumnElement[bool]:
    """is_marketable() in SQL."""
    return and_(
        Candidate.is_bench.is_(True),
        Candidate.bench_status.in_(sorted(MARKETABLE)),
        Candidate.status == CandidateStatus.ACTIVE,
    )


@dataclass(frozen=True, slots=True)
class BenchPool:
    ids: list[uuid.UUID]
    # What to confirm per consultant (unknown visa, tax terms, location; relocation).
    flags: dict[uuid.UUID, list[str]]
    counts: FilterCounts


def pool(db: Session, criteria: JobCriteria, *, now: datetime) -> BenchPool:
    requirement = criteria.requirement
    if requirement is None:
        raise ValueError("only external requirements are matched against the bench")
    excluded = {name: 0 for name in EXCLUSION_REASONS}
    ids: list[uuid.UUID] = []
    flags: dict[uuid.UUID, list[str]] = {}
    job = db.get(JobOrder, criteria.job_id)
    group_id = job.dedupe_group_id if job else None
    client_key = end_client_key(job.end_client) if job else None
    client_id = job.client_id if job else None
    bench = list(
        db.scalars(select(Candidate).where(Candidate.is_bench.is_(True)).order_by(Candidate.id))
    )
    sent = sent_by_candidate(db, [candidate.id for candidate in bench])
    for candidate in bench:
        if not is_marketable(candidate):
            excluded["bench_status"] += 1
            continue
        before = sent.get(candidate.id)
        if (
            before is not None
            and criteria.job_id not in before.job_ids
            and before.blocks(criteria.job_id, group_id, client_key, client_id)
        ):
            excluded["submitted"] += 1
            continue
        result = fit.evaluate(ConsultantTerms.from_candidate(candidate), requirement, now=now)
        if result.blocked_by is not None:
            excluded[result.blocked_by] += 1
            continue
        ids.append(candidate.id)
        flags[candidate.id] = result.flags
    return BenchPool(
        ids, flags, FilterCounts(len(ids) + sum(excluded.values()), len(ids), excluded)
    )


def vector_hits(
    db: Session, ids: list[uuid.UUID], vector: Sequence[float], model: str
) -> dict[uuid.UUID, float]:
    """Cosine similarity to the requirement for every consultant in the pool with a vector."""
    if not ids:
        return {}
    distance = CandidateEmbedding.embedding.cosine_distance(vector)
    rows = db.execute(
        select(CandidateEmbedding.candidate_id, distance.label("distance")).where(
            CandidateEmbedding.model == model, CandidateEmbedding.candidate_id.in_(ids)
        )
    )
    return {row.candidate_id: 1.0 - float(row.distance) for row in rows}
