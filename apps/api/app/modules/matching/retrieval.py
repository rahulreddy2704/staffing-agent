"""Stage 2, retrieval: which eligible candidates are worth scoring.

Two searches are merged, both limited to candidates who pass the hard filters:
- vector: the job's embedding against candidate embeddings (pgvector cosine distance), top
  VECTOR_LIMIT. An exact scan, so the filters never cut an approximate index's results short;
  fine at agency scale (tens of thousands of candidates).
- keyword: the job's skills and title against candidates' skills, profile text and resume text
  (Postgres full-text search), top KEYWORD_LIMIT. It also finds candidates who have no
  embedding yet, and it's the only search until VOYAGE_API_KEY is set.
"""

import hashlib
import logging
import uuid
from collections.abc import Sequence

from sqlalchemy import exists, func, or_, select, true
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.ai.embeddings import Embedder, EmbeddingError
from app.modules.candidates.models import (
    Candidate,
    CandidateEmbedding,
    CandidateResume,
    ResumeStatus,
)
from app.modules.matching import skills
from app.modules.matching.filters import JobCriteria, eligible
from app.modules.matching.scoring import GENERIC_WORDS, title_words

logger = logging.getLogger(__name__)

VECTOR_LIMIT = 100
KEYWORD_LIMIT = 150
MAX_JOB_TEXT = 6_000


def job_embedding_text(criteria: JobCriteria) -> str:
    parts = [criteria.title]
    if criteria.min_years is not None:
        parts.append(f"{float(criteria.min_years):g}+ years of experience")
    if criteria.must_have:
        parts.append("Required: " + ", ".join(criteria.must_have))
    if criteria.nice_to_have:
        parts.append("Nice to have: " + ", ".join(criteria.nice_to_have))
    if criteria.description:
        parts.append(criteria.description)
    return "\n".join(parts)[:MAX_JOB_TEXT]


def content_hash(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()


def embed_job(embedder: Embedder, text: str) -> list[float] | None:
    """The job's query vector, or None when the provider fails (keyword search still runs)."""
    try:
        return embedder.embed([text], input_type="query")[0]
    except EmbeddingError as exc:
        logger.warning("job embedding failed: %s", type(exc).__name__)
        return None


def vector_hits(
    db: Session, criteria: JobCriteria, vector: Sequence[float], model: str
) -> dict[uuid.UUID, float]:
    """Candidate id -> cosine similarity, most similar first."""
    distance = CandidateEmbedding.embedding.cosine_distance(vector)
    rows = db.execute(
        select(CandidateEmbedding.candidate_id, distance.label("distance"))
        .join(Candidate, Candidate.id == CandidateEmbedding.candidate_id)
        .where(CandidateEmbedding.model == model, eligible(criteria))
        .order_by(distance, CandidateEmbedding.candidate_id)
        .limit(VECTOR_LIMIT)
    )
    return {row.candidate_id: 1.0 - float(row.distance) for row in rows}


def _query_text(criteria: JobCriteria) -> str:
    terms = skills.keyword_terms([*criteria.must_have, *criteria.nice_to_have])
    # Specific title words only: "engineer" alone would retrieve every engineer.
    terms += [
        word
        for word in sorted(title_words(criteria.title))
        if len(word) >= 3 and word not in GENERIC_WORDS
    ]
    # websearch syntax: quoted phrases joined by OR. Terms hold only [a-z0-9+#&/ ].
    return " OR ".join(f'"{term}"' for term in dict.fromkeys(terms))


def keyword_hits(
    db: Session,
    criteria: JobCriteria,
    *,
    pool: ColumnElement[bool] | None = None,
    limit: int = KEYWORD_LIMIT,
    reachable: bool = True,
) -> list[uuid.UUID]:
    """Candidate ids, best text match first. `pool` narrows the search to candidates a SQL
    predicate selects (reactivation); `reachable=False` keeps opted-out candidates in."""
    query = _query_text(criteria)
    if not query:
        return []
    tsquery = func.websearch_to_tsquery("english", query)
    raw_skills = sorted({s.lower() for s in (*criteria.must_have, *criteria.nice_to_have)})
    in_resume = exists().where(
        CandidateResume.candidate_id == Candidate.id,
        CandidateResume.status == ResumeStatus.PARSED,
        CandidateResume.search_vector.op("@@")(tsquery),
    )
    rank = func.ts_rank_cd(Candidate.search_vector, tsquery)
    rows = db.execute(
        select(Candidate.id)
        .where(
            eligible(criteria, reachable=reachable),
            pool if pool is not None else true(),
            or_(
                Candidate.search_vector.op("@@")(tsquery),
                Candidate.skill_keys.overlap(raw_skills),
                in_resume,
            ),
        )
        .order_by(rank.desc(), Candidate.id)
        .limit(limit)
    )
    return [row.id for row in rows]
