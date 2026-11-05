"""One hotlist batch (runs in the worker): rank the open job orders for each consultant in it.

- Everything the ranking reads is loaded once for the whole batch: the open job orders, the
  consultants' facts and bench terms, the stored vectors, earlier decisions and assessments.
- Ranking is pure Python per consultant (ranking.py); the AI calls for every consultant run in
  parallel (rerank.py), outside any transaction.
- Each consultant's list is saved in its own transaction that re-checks the run is still
  queued, so a duplicate task delivery can't save twice and one failure doesn't lose the rest.
"""

import logging
import time
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import get_embedder
from app.ai.prompts import load_prompt
from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import Candidate, CandidateEmbedding
from app.modules.hotlists import ranking, rerank
from app.modules.hotlists.models import HotlistItem, HotlistRun, ItemStatus
from app.modules.hotlists.ranking import HOTLIST_SIZE, RERANK_LIMIT, OpenJob, Ranked
from app.modules.jobs.models import JobOrder
from app.modules.matching import bench, terms
from app.modules.matching.filters import JobCriteria
from app.modules.matching.models import JobEmbedding, Match, MatchStatus, Ranker, RunStatus
from app.modules.matching.pipeline import load_facts
from app.modules.matching.rerank import Assessment
from app.modules.matching.scoring import CandidateFacts
from app.modules.matching.terms import ConsultantTerms, RequirementTerms
from app.modules.submissions.duplicates import Sent, end_client_key, sent_by_candidate

logger = logging.getLogger(__name__)

Listed = list[tuple[Ranked, str | None]]


@dataclass(frozen=True, slots=True)
class Previous:
    """What an earlier run saved for a job on this consultant's list."""

    assessed_sha256: str | None
    scored_by: Ranker
    score: int
    reasons: dict[str, Any]

    def assessment(self) -> Assessment:
        r = self.reasons
        return Assessment(
            self.score,
            r.get("summary", ""),
            list(r.get("strengths", [])),
            list(r.get("gaps", [])),
            list(r.get("dropped", [])),
        )


@dataclass
class Consultant:
    run_id: uuid.UUID
    facts: CandidateFacts
    terms: ConsultantTerms
    # The scrubbed profile the AI reads (also what the assessments depend on).
    section: str
    # Jobs a recruiter rejected for this consultant.
    decided: set[uuid.UUID]
    # Where their profile already went (rule 18).
    sent: Sent
    previous: dict[uuid.UUID, Previous]
    similarity: dict[uuid.UUID, float]

    @property
    def id(self) -> uuid.UUID:
        return self.facts.id


@dataclass
class Batch:
    consultants: list[Consultant]
    jobs: list[OpenJob]
    used_embeddings: bool
    # Runs whose consultant left the bench (or stopped being marketed) after being queued.
    skipped: list[uuid.UUID]


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


def consultant_fingerprint(section: str, consultant_terms: ConsultantTerms) -> str:
    """Changes when anything the hotlist reads about the consultant changes."""
    return terms.digest({"profile": section, "terms": consultant_terms.fingerprint()})


def open_jobs(db: Session, now: datetime) -> list[OpenJob]:
    jobs = db.scalars(select(JobOrder).where(terms.open_condition(now)).order_by(JobOrder.id))
    return [
        OpenJob(
            JobCriteria.from_job(job),
            RequirementTerms.from_job(job),
            terms.posted_at(job),
            group_id=job.dedupe_group_id,
            client_key=end_client_key(job.end_client),
            client_id=job.client_id,
        )
        for job in jobs
        if job.title  # a job still being parsed has nothing to match on
    ]


def _similarities(
    db: Session, candidate_ids: list[uuid.UUID], job_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[uuid.UUID, float]]:
    """Consultant -> job -> cosine similarity, from vectors already stored. Nothing is embedded
    here: C1 embeds consultants, and each job's match run embeds the job."""
    embedder = get_embedder()
    result: dict[uuid.UUID, dict[uuid.UUID, float]] = {cid: {} for cid in candidate_ids}
    if embedder is None or not candidate_ids or not job_ids:
        return result
    distance = CandidateEmbedding.embedding.cosine_distance(JobEmbedding.embedding)
    rows = db.execute(
        select(CandidateEmbedding.candidate_id, JobEmbedding.job_id, distance.label("distance"))
        .join(JobEmbedding, JobEmbedding.model == CandidateEmbedding.model)
        .where(
            CandidateEmbedding.model == embedder.model,
            CandidateEmbedding.candidate_id.in_(candidate_ids),
            JobEmbedding.job_id.in_(job_ids),
        )
    )
    for row in rows:
        result[row.candidate_id][row.job_id] = 1.0 - float(row.distance)
    return result


def _decided(db: Session, candidate_ids: list[uuid.UUID]) -> dict[uuid.UUID, set[uuid.UUID]]:
    """Jobs a recruiter rejected for each consultant, on the hotlist or on the job's matches."""
    decided: dict[uuid.UUID, set[uuid.UUID]] = {cid: set() for cid in candidate_ids}
    queries = (
        select(HotlistItem.candidate_id, HotlistItem.job_id).where(
            HotlistItem.candidate_id.in_(candidate_ids),
            HotlistItem.status == ItemStatus.REJECTED,
        ),
        select(Match.candidate_id, Match.job_id).where(
            Match.candidate_id.in_(candidate_ids), Match.status == MatchStatus.REJECTED
        ),
    )
    for query in queries:
        for candidate_id, job_id in db.execute(query):
            decided[candidate_id].add(job_id)
    return decided


def load_batch(agency_id: uuid.UUID, batch_id: uuid.UUID, now: datetime) -> Batch:
    with tenant_session(agency_id) as db:
        runs = {
            run.candidate_id: run
            for run in db.scalars(
                select(HotlistRun).where(
                    HotlistRun.batch_id == batch_id, HotlistRun.status == RunStatus.QUEUED
                )
            )
        }
        people = {
            c.id: c
            for c in db.scalars(select(Candidate).where(Candidate.id.in_(list(runs))))
            if bench.is_marketable(c)
        }
        ids = sorted(people)
        facts, names = load_facts(db, None, ids, {})
        jobs = open_jobs(db, now)
        similarity = _similarities(db, ids, [job.id for job in jobs])
        decided = _decided(db, ids)
        sent = sent_by_candidate(db, ids)
        previous: dict[uuid.UUID, dict[uuid.UUID, Previous]] = {cid: {} for cid in ids}
        for item in db.scalars(select(HotlistItem).where(HotlistItem.candidate_id.in_(ids))):
            previous[item.candidate_id][item.job_id] = Previous(
                item.assessed_sha256, item.scored_by, item.score, dict(item.reasons or {})
            )
    consultants = [
        Consultant(
            run_id=runs[fact.id].id,
            facts=fact,
            terms=ConsultantTerms.from_candidate(people[fact.id]),
            section=rerank.consultant_section(fact, names.get(fact.id, ())),
            decided=decided[fact.id],
            sent=sent.get(fact.id, Sent()),
            previous=previous[fact.id],
            similarity=similarity[fact.id],
        )
        for fact in facts
    ]
    skipped = [run.id for cid, run in runs.items() if cid not in people]
    used = any(similarity.values())
    return Batch(consultants, jobs, used, skipped)


def _split(consultant: Consultant, top: list[Ranked]) -> rerank.Pending:
    """The jobs to send to the AI: those without an assessment of the same inputs."""
    todo = []
    for entry in top:
        body = rerank.requirement_body(entry.job.criteria, entry.rule)
        key = rerank.assessment_key(consultant.section, body)
        before = consultant.previous.get(entry.job.id)
        if before is None or before.scored_by is not Ranker.AI or before.assessed_sha256 != key:
            todo.append((entry, body, key))
    return rerank.Pending(consultant.id, consultant.section, todo)


def _final(
    consultant: Consultant, top: list[Ranked], outcome: rerank.Outcome | None
) -> tuple[Listed, Ranker, str | None, str | None]:
    """The listed jobs, the ranker, a warning and the model."""
    if not top:
        return [], Ranker.RULES, None, None
    if outcome is not None and outcome.warning is not None:
        return [(entry, None) for entry in top[:HOTLIST_SIZE]], Ranker.RULES, outcome.warning, None
    fresh = outcome.assessments if outcome is not None else {}
    scored: Listed = []
    for entry in top:
        if entry.job.id in fresh:
            ai, key = fresh[entry.job.id]
        else:
            before = consultant.previous[entry.job.id]
            ai, key = before.assessment(), before.assessed_sha256
        scored.append((replace(entry, ai=ai), key))
    scored.sort(key=lambda pair: ranking.order(pair[0]))
    return scored[:HOTLIST_SIZE], Ranker.AI, None, outcome.model if outcome else None


def run_batch(agency_id: uuid.UUID, batch_id: uuid.UUID) -> None:
    started = time.perf_counter()
    now = datetime.now(UTC)
    batch = load_batch(agency_id, batch_id, now)
    for run_id in batch.skipped:
        mark_failed(agency_id, run_id, "The consultant is no longer being marketed.")
    load_ms = _ms(started)

    rules_start = time.perf_counter()
    results: dict[uuid.UUID, ranking.Ranking] = {}
    pending = []
    for consultant in batch.consultants:
        result = ranking.rank_by_rules(
            consultant.facts,
            consultant.terms,
            batch.jobs,
            similarity=consultant.similarity,
            decided=consultant.decided,
            now=now,
            sent=consultant.sent,
        )
        results[consultant.id] = result
        todo = _split(consultant, result.ranked[:RERANK_LIMIT])
        if todo.items:
            pending.append(todo)
    rules_ms = _ms(rules_start)

    ai_start = time.perf_counter()
    outcomes = rerank.rerank(pending)
    ai_ms = _ms(ai_start)
    prompt_id = load_prompt(rerank.PROMPT_NAME).id

    for consultant in batch.consultants:
        result = results[consultant.id]
        listed, ranker, warning, model = _final(
            consultant, result.ranked[:RERANK_LIMIT], outcomes.get(consultant.id)
        )
        try:
            save_results(
                agency_id,
                consultant.run_id,
                listed=listed,
                stats={
                    "inputs_sha256": consultant_fingerprint(consultant.section, consultant.terms),
                    "ranker": ranker,
                    "prompt_id": prompt_id if ranker is Ranker.AI else None,
                    "model": model,
                    "used_embeddings": bool(consultant.similarity),
                    "jobs_total": result.jobs_total,
                    "eligible_count": result.eligible_count,
                    "ranked_count": len(listed),
                    "excluded": result.excluded,
                    "warning": warning[:300] if warning else None,
                },
                timings={"load": load_ms, "rules": rules_ms, "ai": ai_ms, "total": _ms(started)},
            )
        except Exception:
            logger.exception("saving hotlist run %s failed", consultant.run_id)
            mark_failed(
                agency_id, consultant.run_id, "The hotlist couldn't be saved. Refresh to try again."
            )


def _apply(item: HotlistItem, entry: Ranked, key: str | None, run_id: uuid.UUID, rank: int) -> None:
    rule, ai = entry.rule, entry.ai
    item.run_id = run_id
    item.rank = rank
    item.rules_score = rule.score
    item.similarity = entry.similarity
    item.skill_coverage = [evidence.as_json() for evidence in rule.coverage]
    item.flags = entry.flags
    if ai is not None:
        item.score, item.scored_by, item.assessed_sha256 = ai.score, Ranker.AI, key
        item.reasons = {"summary": ai.summary, "strengths": ai.strengths, "gaps": ai.gaps}
        if ai.dropped:
            item.reasons["dropped"] = ai.dropped
    else:
        item.score, item.scored_by, item.assessed_sha256 = rule.score, Ranker.RULES, None
        item.reasons = {"summary": rule.summary, "strengths": rule.strengths, "gaps": rule.gaps}


def save_results(
    agency_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    listed: Listed,
    stats: dict[str, Any],
    timings: dict[str, int],
) -> None:
    with tenant_session(agency_id) as db:
        run = db.scalar(select(HotlistRun).where(HotlistRun.id == run_id).with_for_update())
        if run is None or run.status is not RunStatus.QUEUED:
            return  # another delivery of this task got here first
        now = datetime.now(UTC)
        existing = {
            item.job_id: item
            for item in db.scalars(
                select(HotlistItem).where(HotlistItem.candidate_id == run.candidate_id)
            )
        }
        for rank, (entry, key) in enumerate(listed, start=1):
            item = existing.pop(entry.job.id, None)
            if item is None:
                item = HotlistItem(
                    id=uuid.uuid4(),
                    candidate_id=run.candidate_id,
                    job_id=entry.job.id,
                    first_ranked_at=now,
                )
                db.add(item)
            _apply(item, entry, key, run.id, rank)
        for item in existing.values():
            if item.status is ItemStatus.NEW:
                db.delete(item)  # undecided and no longer on the list
            else:
                item.rank = None  # a recruiter decided; keep it
        for name, value in stats.items():
            setattr(run, name, value)
        run.status = RunStatus.COMPLETED
        run.completed_at = now
        run.timings = timings
        log_activity(
            db,
            actor=Actor.ai() if run.ranker is Ranker.AI else Actor.system(),
            action="hotlist_run.completed",
            entity_type="hotlist_run",
            entity_id=run.id,
            metadata={
                "candidate_id": run.candidate_id,
                "ranker": run.ranker,
                "ranked": run.ranked_count,
                "eligible": run.eligible_count,
                "ms": timings.get("total"),
            },
        )
        db.commit()


def mark_failed(agency_id: uuid.UUID, run_id: uuid.UUID, message: str) -> None:
    with tenant_session(agency_id) as db:
        run = db.scalar(select(HotlistRun).where(HotlistRun.id == run_id).with_for_update())
        if run is None or run.status is not RunStatus.QUEUED:
            return
        run.status = RunStatus.FAILED
        run.error = message[:500]
        run.completed_at = datetime.now(UTC)
        log_activity(
            db,
            actor=Actor.system(),
            action="hotlist_run.failed",
            entity_type="hotlist_run",
            entity_id=run.id,
            metadata={"candidate_id": run.candidate_id, "error": run.error},
        )
        db.commit()


def run_safely(agency_id: uuid.UUID, batch_id: uuid.UUID) -> None:
    """The task body: a crash marks the batch's unfinished runs failed instead of queued."""
    try:
        run_batch(agency_id, batch_id)
    except Exception:
        logger.exception("hotlist batch %s failed", batch_id)
        with tenant_session(agency_id) as db:
            ids = list(
                db.scalars(
                    select(HotlistRun.id).where(
                        HotlistRun.batch_id == batch_id, HotlistRun.status == RunStatus.QUEUED
                    )
                )
            )
        for run_id in ids:
            mark_failed(agency_id, run_id, "The hotlist couldn't be made. Refresh to try again.")
