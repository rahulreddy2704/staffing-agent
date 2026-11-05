"""BS1's raw postings become requirements (the BS1 hookup).

After a source run stores new postings, the runner queues requirements.ingest_postings for
the agency (queue()). The task turns every raw posting that has no requirement yet into one,
oldest first, one transaction each, so a posting that fails never holds up the others.
Postings already past REQUIREMENT_FRESH_DAYS are left alone, so the first run after this
hookup doesn't fill the feed history with expired roles.

A raw posting becomes at most one requirement: the check runs under the agency's intake lock,
and `UNIQUE (agency_id, raw_posting_id)` backs it up.

BS8: each batch is screened by the intake gate (gate.py) before any requirement is made. In
enforce mode the postings it blocks are skipped; in observe mode every posting goes on as before.
A posting the gate has blocked (rejected or held) is never picked up again, and a posting whose
text was cleared is never ingested.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.db import run_after_commit
from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.jobs.models import JobOrder
from app.modules.requirements import gate, gate_rules, service
from app.modules.requirements.models import BLOCKING_STATUSES, GateDecision
from app.modules.requirements.postings import job_source, posting_in
from app.modules.sources.models import RawPosting

logger = logging.getLogger(__name__)

BATCH = 100


@dataclass(frozen=True, slots=True)
class IngestResult:
    created: int
    failed: int
    # More postings were waiting than one batch takes.
    remaining: bool
    # Postings the gate blocked in this batch (they are not retried).
    screened: int = 0


def queue(db: Session, agency_id: uuid.UUID) -> None:
    """Turn the agency's new raw postings into requirements once `db` commits."""
    from app.modules.requirements.tasks import ingest_postings

    run_after_commit(db, lambda: ingest_postings.delay(str(agency_id)))


def _pending(db: Session, limit: int) -> list[uuid.UUID]:
    fresh_since = service.now() - timedelta(days=get_settings().requirement_fresh_days)
    has_requirement = select(JobOrder.id).where(JobOrder.raw_posting_id == RawPosting.id)
    blocked = select(GateDecision.id).where(
        GateDecision.raw_posting_id == RawPosting.id,
        GateDecision.status.in_(BLOCKING_STATUSES),
    )
    return list(
        db.scalars(
            select(RawPosting.id)
            .where(
                ~has_requirement.exists(),
                ~blocked.exists(),
                RawPosting.text_cleared_at.is_(None),
                RawPosting.ingest_failed_at.is_(None),
                func.coalesce(RawPosting.posted_at, RawPosting.fetched_at) >= fresh_since,
            )
            .order_by(RawPosting.fetched_at, RawPosting.id)
            .limit(limit)
        )
    )


def ingest_one(agency_id: uuid.UUID, raw_posting_id: uuid.UUID) -> bool:
    """One raw posting as a requirement, committed. False when it already is one."""
    with tenant_session(agency_id) as db:
        service.lock(db, agency_id)
        if db.scalar(select(JobOrder.id).where(JobOrder.raw_posting_id == raw_posting_id)):
            return False
        raw = db.scalar(
            select(RawPosting)
            .where(RawPosting.id == raw_posting_id)
            .options(selectinload(RawPosting.source))
        )
        if raw is None:
            return False
        adapter = raw.source.adapter
        service.create_requirement(
            db,
            agency_id=agency_id,
            actor=Actor.system(),
            posting=posting_in(raw, adapter),
            source=job_source(adapter),
            source_id=raw.source_id,
            raw_posting_id=raw.id,
            gate_fingerprint=gate_rules.view_of(raw, adapter).fingerprint,
        )
        db.commit()
        return True


def _mark_failed(agency_id: uuid.UUID, raw_posting_id: uuid.UUID) -> None:
    with tenant_session(agency_id) as db:
        raw = db.get(RawPosting, raw_posting_id)
        if raw is None:
            return
        raw.ingest_failed_at = service.now()
        log_activity(
            db,
            actor=Actor.system(),
            action="requirement.ingest_failed",
            entity_type="raw_posting",
            entity_id=raw.id,
            metadata={"source_id": str(raw.source_id), "external_id": raw.external_id},
        )
        db.commit()


def ingest_pending(agency_id: uuid.UUID, *, limit: int = BATCH) -> IngestResult:
    with tenant_session(agency_id) as db:
        pending = _pending(db, limit + 1)
    batch = pending[:limit]
    blocked = gate.screen(agency_id, batch)
    created = failed = 0
    for raw_posting_id in batch:
        if raw_posting_id in blocked:
            continue
        try:
            created += ingest_one(agency_id, raw_posting_id)
        except Exception:
            logger.exception("raw posting %s: couldn't make a requirement", raw_posting_id)
            _mark_failed(agency_id, raw_posting_id)
            failed += 1
    return IngestResult(
        created=created,
        failed=failed,
        remaining=len(pending) > limit,
        screened=len(blocked),
    )
