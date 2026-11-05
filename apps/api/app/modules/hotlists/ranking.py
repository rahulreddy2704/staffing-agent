"""Consultant -> job orders: C3's ranking turned around, for one bench consultant. No I/O.

1. Hard filters: the bench filters (fit.py) against every open job order. Jobs a recruiter
   already turned down for this consultant (on the hotlist, or on the job's matches) are left
   out too, and so is any job whose end client or role the consultant was already sent to
   (rule 18: submissions/duplicates.py).
2. No retrieval cut-off: the open job orders are loaded once per batch (pipeline.py) and every
   one that passes the filters is scored, with the consultant's skill evidence prepared once.
3. The rules score is C3's (scoring.py), with the vector similarity rescaled across this
   consultant's jobs; a job with none of its must-haves and no real title match isn't listed.
4. The best RERANK_LIMIT go to the AI (rerank.py); the best HOTLIST_SIZE are listed.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from app.modules.matching import fit, scoring
from app.modules.matching.filters import JobCriteria
from app.modules.matching.rerank import Assessment
from app.modules.matching.scoring import CandidateFacts, RuleScore
from app.modules.matching.terms import ConsultantTerms, RequirementTerms
from app.modules.submissions.duplicates import Sent

HOTLIST_SIZE = 15
RERANK_LIMIT = 20
# "decided": a recruiter rejected the job for this consultant already. "submitted": the
# consultant was already sent to this end client or role, through any vendor (rule 18).
EXCLUSION_REASONS = ("decided", "submitted", *fit.CHECKS)


@dataclass(frozen=True, slots=True)
class OpenJob:
    criteria: JobCriteria
    terms: RequirementTerms
    posted_at: datetime
    # What rule 18 compares: BS2's dedupe group, the end client's key and the agency client.
    group_id: uuid.UUID | None = None
    client_key: str | None = None
    client_id: uuid.UUID | None = None

    @property
    def id(self) -> uuid.UUID:
        return self.criteria.job_id


@dataclass(frozen=True, slots=True)
class Ranked:
    job: OpenJob
    rule: RuleScore
    # Cosine similarity of the consultant and job vectors (not rescaled); None without one.
    similarity: float | None
    flags: list[str]
    ai: Assessment | None = None

    @property
    def score(self) -> int:
        return self.ai.score if self.ai else self.rule.score


@dataclass
class Ranking:
    ranked: list[Ranked]
    excluded: dict[str, int] = field(default_factory=dict)
    jobs_total: int = 0
    eligible_count: int = 0


def order(item: Ranked) -> tuple[int, int, float, float, str]:
    """Best score first; ties go to the closer vector match, then the newer posting."""
    return (
        -item.score,
        -item.rule.score,
        -(item.similarity or 0.0),
        -item.job.posted_at.timestamp(),
        str(item.job.id),
    )


def _scaled(similarity: dict[uuid.UUID, float]) -> dict[uuid.UUID, float]:
    """Similarities rescaled to 0-1 across the consultant's jobs, as C3 does per job."""
    if not similarity:
        return {}
    low, high = min(similarity.values()), max(similarity.values())
    spread = high - low
    return {key: (value - low) / spread if spread > 0 else 1.0 for key, value in similarity.items()}


def rank_by_rules(
    facts: CandidateFacts,
    terms: ConsultantTerms,
    jobs: list[OpenJob],
    *,
    similarity: dict[uuid.UUID, float],
    decided: set[uuid.UUID],
    now: datetime,
    sent: Sent | None = None,
) -> Ranking:
    """Every open job the consultant fits, in rules order (the AI reranks the top later)."""
    excluded = {name: 0 for name in EXCLUSION_REASONS}
    passed: list[tuple[OpenJob, list[str]]] = []
    for job in jobs:
        if job.id in decided:
            excluded["decided"] += 1
            continue
        if sent is not None and sent.blocks(job.id, job.group_id, job.client_key, job.client_id):
            excluded["submitted"] += 1
            continue
        result = fit.evaluate(terms, job.terms, now=now)
        if result.blocked_by is not None:
            excluded[result.blocked_by] += 1
            continue
        passed.append((job, result.flags))
    scaled = _scaled({job.id: similarity[job.id] for job, _ in passed if job.id in similarity})
    skills = scoring.candidate_skills(facts)
    ranked = []
    for job, flags in passed:
        rule = scoring.score(job.criteria, facts, scaled.get(job.id), skills=skills)
        if scoring.worth_ranking(rule):
            ranked.append(Ranked(job, rule, similarity.get(job.id), flags))
    ranked.sort(key=order)
    return Ranking(ranked, excluded, len(jobs), len(passed))
