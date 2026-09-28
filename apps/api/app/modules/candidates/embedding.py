"""Candidate embeddings for matching (C3 searches them).

The embedded text holds what a candidate can do: title, summary, skills, recent roles,
education and certifications. It never includes the name, contact details, location, work
authorization or dates (graduation years hint at age). Rule 7: protected attributes stay out
of matching, and filters handle location and work authorization.
"""

import hashlib
import logging
import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import get_embedder
from app.core.db import run_after_commit
from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import (
    Candidate,
    CandidateEmbedding,
    CandidateResume,
    ResumeStatus,
)

logger = logging.getLogger(__name__)

MAX_ROLES = 6
MAX_TEXT_CHARS = 8_000
# Fields that change the embedded text; editing one re-embeds the candidate.
EMBEDDED_FIELDS = frozenset({"title", "summary", "skills", "years_experience"})


def embedding_text(candidate: Candidate, parsed: dict[str, Any] | None) -> str:
    parts: list[str] = []
    if candidate.title:
        parts.append(candidate.title)
    if candidate.years_experience is not None:
        parts.append(f"{candidate.years_experience} years of experience")
    if candidate.summary:
        parts.append(candidate.summary)
    if candidate.skills:
        parts.append("Skills: " + ", ".join(candidate.skills))
    parsed = parsed or {}
    roles = []
    for job in (parsed.get("work_history") or [])[:MAX_ROLES]:
        title, company = job.get("title"), job.get("company")
        if title and company:
            roles.append(f"{title} at {company}")
        elif title or company:
            roles.append(title or company)
    if roles:
        parts.append("Experience: " + "; ".join(roles))
    degrees = [
        " in ".join(p for p in (entry.get("degree"), entry.get("field_of_study")) if p)
        for entry in parsed.get("education") or []
    ]
    if degrees := [d for d in degrees if d]:
        parts.append("Education: " + "; ".join(degrees))
    certs = [cert.get("name") for cert in parsed.get("certifications") or [] if cert.get("name")]
    if certs:
        parts.append("Certifications: " + "; ".join(certs))
    return "\n".join(parts)[:MAX_TEXT_CHARS]


def content_hash(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()


def enqueue_embedding(
    db: Session, agency_id: uuid.UUID, candidate_ids: Iterable[uuid.UUID]
) -> None:
    """Embed these candidates after the caller's transaction commits."""
    from app.modules.candidates.tasks import embed_candidates

    ids = sorted({str(candidate_id) for candidate_id in candidate_ids})
    if ids:
        run_after_commit(db, lambda: embed_candidates.delay(str(agency_id), ids))


def _latest_parses(db: Session, candidate_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    rows = db.execute(
        select(CandidateResume.candidate_id, CandidateResume.parsed_json)
        .where(
            CandidateResume.candidate_id.in_(candidate_ids),
            CandidateResume.status == ResumeStatus.PARSED,
        )
        .order_by(CandidateResume.version.desc())
    )
    latest: dict[uuid.UUID, dict[str, Any]] = {}
    for row in rows:
        latest.setdefault(row.candidate_id, row.parsed_json or {})
    return latest


def embed_candidates(agency_id: uuid.UUID, candidate_ids: list[uuid.UUID]) -> int:
    """Create or refresh embeddings; returns how many were written. Skips unchanged text."""
    embedder = get_embedder()
    if embedder is None:
        logger.info("embeddings not configured (VOYAGE_API_KEY); skipping %d", len(candidate_ids))
        return 0

    with tenant_session(agency_id) as db:
        candidates = list(db.scalars(select(Candidate).where(Candidate.id.in_(candidate_ids))))
        parses = _latest_parses(db, [c.id for c in candidates])
        existing = {
            row.candidate_id: row.content_sha256
            for row in db.execute(
                select(CandidateEmbedding.candidate_id, CandidateEmbedding.content_sha256).where(
                    CandidateEmbedding.candidate_id.in_([c.id for c in candidates])
                )
            )
        }
        pending: list[tuple[uuid.UUID, str, str]] = []
        for candidate in candidates:
            text = embedding_text(candidate, parses.get(candidate.id))
            digest = content_hash(embedder.model, text)
            if text and existing.get(candidate.id) != digest:
                pending.append((candidate.id, text, digest))
    if not pending:
        return 0

    # The vendor call happens outside any transaction.
    vectors = embedder.embed([text for _, text, _ in pending], input_type="document")

    with tenant_session(agency_id) as db:
        # Locking the candidates serializes two embed tasks for the same candidate.
        db.execute(
            select(Candidate.id)
            .where(Candidate.id.in_([cid for cid, _, _ in pending]))
            .order_by(Candidate.id)
            .with_for_update()
        )
        rows = {
            row.candidate_id: row
            for row in db.scalars(
                select(CandidateEmbedding).where(
                    CandidateEmbedding.candidate_id.in_([cid for cid, _, _ in pending])
                )
            )
        }
        for (candidate_id, _, digest), vector in zip(pending, vectors, strict=True):
            row = rows.get(candidate_id)
            if row is None:
                row = CandidateEmbedding(id=uuid.uuid4(), candidate_id=candidate_id)
                db.add(row)
            row.model, row.content_sha256, row.embedding = embedder.model, digest, vector
            log_activity(
                db,
                actor=Actor.system(),
                action="candidate.embedded",
                entity_type="candidate",
                entity_id=candidate_id,
                metadata={"model": embedder.model},
            )
        db.commit()
    return len(pending)
