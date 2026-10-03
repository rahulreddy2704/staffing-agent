"""One matching run (runs in the worker): filter, retrieve, score, rerank, save.

Vendor calls (the job embedding, the AI rerank) happen outside any transaction. The results
are saved in one transaction that re-checks the run is still queued, so a duplicate task
delivery can't save twice. Recruiter decisions on earlier matches are kept.
"""

import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import get_embedder
from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates import normalize
from app.modules.candidates.models import Candidate, CandidateResume, ResumeStatus
from app.modules.jobs.models import JobOrder
from app.modules.matching import bench, filters, rerank, retrieval, scoring
from app.modules.matching.filters import JobCriteria
from app.modules.matching.models import (
    JobEmbedding,
    Match,
    MatchRun,
    MatchStatus,
    Ranker,
    RunStatus,
)
from app.modules.matching.scoring import CandidateFacts, Role, RuleScore
from app.modules.submissions.models import Submission

logger = logging.getLogger(__name__)

# The best this many are stored and shown (the UI shows 20 first).
KEEP = rerank.RERANK_LIMIT


@dataclass
class _Timer:
    started: float = field(default_factory=time.perf_counter)
    marks: dict[str, int] = field(default_factory=dict)
    _last: float = 0.0

    def mark(self, name: str) -> None:
        now = time.perf_counter()
        self.marks[name] = round((now - (self._last or self.started)) * 1000)
        self._last = now

    def total(self) -> dict[str, int]:
        return self.marks | {"total": round((time.perf_counter() - self.started) * 1000)}


@dataclass(frozen=True, slots=True)
class Ranked:
    facts: CandidateFacts
    rule: RuleScore
    ai: rerank.Assessment | None


def _month(value: Any) -> int | None:
    if not isinstance(value, str) or len(value) < 4 or not value[:4].isdigit():
        return None
    month = value[5:7]
    return int(value[:4]) * 12 + (int(month) if month.isdigit() else 7) - 1


def _roles(parsed: dict[str, Any], today: date) -> list[Role]:
    now = today.year * 12 + today.month - 1
    roles = []
    for job in parsed.get("work_history") or []:
        if not isinstance(job, dict):
            continue
        start = _month(job.get("start_date"))
        end = now if job.get("is_current") else _month(job.get("end_date"))
        years = (
            (end - start + 1) / 12
            if start is not None and end is not None and end >= start
            else None
        )
        roles.append(Role(job.get("title"), job.get("company"), years, bool(job.get("is_current"))))
    return roles


def _education(parsed: dict[str, Any]) -> list[str]:
    result = []
    for entry in parsed.get("education") or []:
        if isinstance(entry, dict):
            parts = [p for p in (entry.get("degree"), entry.get("field_of_study")) if p]
            if parts:
                result.append(" in ".join(parts))
    return result


def load_facts(
    db: Session,
    criteria: JobCriteria | None,
    ids: list[uuid.UUID],
    similarity: dict[uuid.UUID, float],
    *,
    flags: dict[uuid.UUID, list[str]] | None = None,
) -> tuple[list[CandidateFacts], dict[uuid.UUID, tuple[str, ...]]]:
    """The facts scoring uses, plus each candidate's name words (only to scrub them out).

    `flags` replaces filters.flags() (the bench filters flag a requirement's matches); a
    hotlist, which has no single job, passes no criteria and gets no flags."""
    candidates = {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_(ids)))}
    resumes: dict[uuid.UUID, tuple[str | None, dict[str, Any]]] = {}
    rows = db.execute(
        select(CandidateResume.candidate_id, CandidateResume.raw_text, CandidateResume.parsed_json)
        .where(CandidateResume.candidate_id.in_(ids), CandidateResume.status == ResumeStatus.PARSED)
        .order_by(CandidateResume.candidate_id, CandidateResume.version.desc())
    )
    for row in rows:
        resumes.setdefault(row.candidate_id, (row.raw_text, row.parsed_json or {}))
    today = datetime.now(UTC).date()
    facts, names = [], {}
    for candidate_id in ids:
        candidate = candidates.get(candidate_id)
        if candidate is None:
            continue
        text, parsed = resumes.get(candidate_id, (None, {}))
        facts.append(
            CandidateFacts(
                id=candidate.id,
                title=candidate.title,
                years=candidate.years_experience,
                skills=list(candidate.skills or []),
                summary=candidate.summary,
                city=candidate.city,
                state=candidate.state,
                roles=_roles(parsed, today),
                education=_education(parsed),
                certifications=[
                    c["name"]
                    for c in parsed.get("certifications") or []
                    if isinstance(c, dict) and c.get("name")
                ],  # fmt: skip
                resume_text=text,
                flags=(
                    flags.get(candidate_id, [])
                    if flags is not None
                    else filters.flags(criteria, candidate)
                    if criteria is not None
                    else []
                ),  # fmt: skip
                similarity=similarity.get(candidate_id),
            )
        )
        # Folded ("jose") and as written ("josé"), so either spelling is scrubbed.
        written = re.findall(r"[^\W\d_]{2,}", candidate.full_name.lower())
        names[candidate.id] = tuple({*normalize.name_tokens(candidate.full_name), *written})
    return facts, names


def _scaled(similarity: dict[uuid.UUID, float]) -> dict[uuid.UUID, float]:
    """Similarities rescaled to 0-1 within the run (raw cosine values bunch together)."""
    if not similarity:
        return {}
    low, high = min(similarity.values()), max(similarity.values())
    spread = high - low
    return {cid: (value - low) / spread if spread > 0 else 1.0 for cid, value in similarity.items()}


def _order(item: Ranked) -> tuple[int, int, float, str]:
    score = item.ai.score if item.ai else item.rule.score
    return (-score, -item.rule.score, -(item.facts.similarity or 0.0), str(item.facts.id))


def run_matching(agency_id: uuid.UUID, run_id: uuid.UUID) -> None:
    timer = _Timer()
    with tenant_session(agency_id) as db:
        run = db.get(MatchRun, run_id)
        if run is None or run.status is not RunStatus.QUEUED:
            logger.info("match run %s is no longer queued; skipping", run_id)
            return
        job = db.get(JobOrder, run.job_id)
        if job is None:
            return
        criteria = JobCriteria.from_job(job)
        stored = db.scalar(select(JobEmbedding).where(JobEmbedding.job_id == job.id))
        stored_key = (stored.model, stored.content_sha256) if stored else None
        stored_vector = list(stored.embedding) if stored is not None else None

    # The job's vector: reused when the job and model haven't changed.
    embedder = get_embedder()
    vector, new_embedding, warnings = None, None, []
    if embedder is not None:
        text = retrieval.job_embedding_text(criteria)
        digest = retrieval.content_hash(embedder.model, text)
        if stored_key == (embedder.model, digest):
            vector = stored_vector
        else:
            vector = retrieval.embed_job(embedder, text)
            if vector is None:
                warnings.append("Vector search was unavailable, so only keyword search ran.")
            else:
                new_embedding = (embedder.model, digest, vector)
    timer.mark("embed")

    with tenant_session(agency_id) as db:
        if criteria.requirement is not None:
            # An external requirement: the marketable bench, after the bench filters (BS3).
            bench_pool = bench.pool(db, criteria, now=datetime.now(UTC))
            counts = bench_pool.counts
            timer.mark("filter")
            pool = bench_pool.ids
            similarity = (
                bench.vector_hits(db, pool, vector, embedder.model)
                if vector is not None and embedder is not None
                else {}
            )
            facts, names = load_facts(db, criteria, pool, similarity, flags=bench_pool.flags)
        else:
            counts = filters.count_exclusions(db, criteria)
            timer.mark("filter")
            similarity = (
                retrieval.vector_hits(db, criteria, vector, embedder.model)
                if vector is not None and embedder is not None
                else {}
            )
            keyword = retrieval.keyword_hits(db, criteria)
            pool = list(dict.fromkeys([*similarity, *keyword]))
            facts, names = load_facts(db, criteria, pool, similarity)
    timer.mark("retrieve")

    scaled = _scaled(similarity)
    rules = {f.id: scoring.score(criteria, f, scaled.get(f.id)) for f in facts}
    by_rules = sorted(
        (Ranked(f, rules[f.id], None) for f in facts if scoring.worth_ranking(rules[f.id])),
        key=_order,
    )[: rerank.RERANK_LIMIT]
    entries = [rerank.Entry(r.facts, r.rule, names.get(r.facts.id, ())) for r in by_rules]
    ranker, prompt_id, model = Ranker.RULES, None, None
    ranked = by_rules
    try:
        # Nobody to rank: no AI call, and the run says "rules".
        result = rerank.rerank(criteria, entries) if entries else None
    except rerank.RerankUnavailable as exc:
        warnings.append(str(exc))
        result = None
    if result is not None:
        ranker, prompt_id, model = Ranker.AI, result.prompt_id, result.model
        ranked = sorted(
            (Ranked(r.facts, r.rule, result.assessments.get(r.facts.id)) for r in by_rules),
            key=_order,
        )
    timer.mark("rank")

    save_results(
        agency_id,
        run_id,
        ranked=ranked[:KEEP],
        stats={
            "inputs_sha256": criteria.fingerprint(),
            "ranker": ranker,
            "prompt_id": prompt_id,
            "model": model,
            "used_embeddings": bool(similarity),
            "candidates_total": counts.total,
            "eligible_count": counts.eligible,
            "retrieved_count": len(pool),
            "ranked_count": min(len(ranked), KEEP),
            "excluded": counts.excluded,
            "warning": " ".join(warnings)[:300] or None,
        },
        new_embedding=new_embedding,
        timer=timer,
    )


def _apply(match: Match, item: Ranked, run_id: uuid.UUID, rank: int) -> None:
    rule, ai = item.rule, item.ai
    match.run_id = run_id
    match.rank = rank
    match.rules_score = rule.score
    match.similarity = item.facts.similarity
    match.skill_coverage = [evidence.as_json() for evidence in rule.coverage]
    match.flags = item.facts.flags
    if ai is not None:
        match.score, match.scored_by = ai.score, Ranker.AI
        match.reasons = {"summary": ai.summary, "strengths": ai.strengths, "gaps": ai.gaps}
        if ai.dropped:
            match.reasons["dropped"] = ai.dropped
    else:
        match.score, match.scored_by = rule.score, Ranker.RULES
        match.reasons = {"summary": rule.summary, "strengths": rule.strengths, "gaps": rule.gaps}


def save_results(
    agency_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    ranked: list[Ranked],
    stats: dict[str, Any],
    new_embedding: tuple[str, str, list[float]] | None,
    timer: _Timer,
) -> None:
    with tenant_session(agency_id) as db:
        run = db.scalar(select(MatchRun).where(MatchRun.id == run_id).with_for_update())
        if run is None or run.status is not RunStatus.QUEUED:
            return  # another delivery of this task got here first
        existing = {
            m.candidate_id: m for m in db.scalars(select(Match).where(Match.job_id == run.job_id))
        }
        # Consultants whose submission for this requirement already went out (BS5), perhaps
        # before this job was ever matched: their match is "applied", never back to new.
        applied = set(
            db.scalars(
                select(Submission.candidate_id).where(
                    Submission.job_id == run.job_id, Submission.applied_at.is_not(None)
                )
            )
        )
        for rank, item in enumerate(ranked, start=1):
            match = existing.pop(item.facts.id, None)
            if match is None:
                match = Match(
                    id=uuid.uuid4(),
                    job_id=run.job_id,
                    candidate_id=item.facts.id,
                    status=MatchStatus.NEW,
                )
                db.add(match)
            _apply(match, item, run.id, rank)
            if item.facts.id in applied and match.status is MatchStatus.NEW:
                match.status = MatchStatus.APPLIED
        for match in existing.values():
            if match.status is MatchStatus.NEW:
                db.delete(match)  # undecided and no longer in the results
            else:
                match.rank = None  # a recruiter decided; keep it
        if new_embedding is not None:
            model, digest, vector = new_embedding
            row = db.scalar(select(JobEmbedding).where(JobEmbedding.job_id == run.job_id))
            if row is None:
                row = JobEmbedding(id=uuid.uuid4(), job_id=run.job_id)
                db.add(row)
            row.model, row.content_sha256, row.embedding = model, digest, vector
        for name, value in stats.items():
            setattr(run, name, value)
        run.status = RunStatus.COMPLETED
        run.completed_at = datetime.now(UTC)
        run.timings = timer.total()
        log_activity(
            db,
            actor=Actor.ai() if run.ranker is Ranker.AI else Actor.system(),
            action="match_run.completed",
            entity_type="match_run",
            entity_id=run.id,
            metadata={
                "job_id": run.job_id,
                "ranker": run.ranker,
                "ranked": run.ranked_count,
                "eligible": run.eligible_count,
                "ms": run.timings["total"],
            },
        )
        # The bench's hotlists rank the new or changed job too (BS3, debounced per agency).
        from app.modules.hotlists import service as hotlists

        hotlists.on_job_matched(db, agency_id=agency_id, job_id=run.job_id)
        db.commit()


def mark_failed(agency_id: uuid.UUID, run_id: uuid.UUID, message: str) -> None:
    with tenant_session(agency_id) as db:
        run = db.scalar(select(MatchRun).where(MatchRun.id == run_id).with_for_update())
        if run is None or run.status is not RunStatus.QUEUED:
            return
        run.status = RunStatus.FAILED
        run.error = message[:500]
        run.completed_at = datetime.now(UTC)
        log_activity(
            db,
            actor=Actor.system(),
            action="match_run.failed",
            entity_type="match_run",
            entity_id=run.id,
            metadata={"job_id": run.job_id, "error": run.error},
        )
        db.commit()


def run_safely(agency_id: uuid.UUID, run_id: uuid.UUID) -> None:
    """The task body: a crash marks the run failed instead of leaving it queued."""
    try:
        run_matching(agency_id, run_id)
    except Exception:
        logger.exception("match run %s failed", run_id)
        mark_failed(agency_id, run_id, "Matching failed. Try running it again.")
