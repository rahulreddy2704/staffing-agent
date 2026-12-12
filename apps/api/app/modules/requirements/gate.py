"""The BS8 intake gate: screens raw postings before they become requirements (ADR 024-026).

screen() decides every undecided posting of one batch in one transaction, under the agency's
intake lock. Each batch writes one activity row (rule 2), and the decisions, the per-source
daily counts and the text clearing commit together. In observe mode nothing is blocked: the
decisions are recorded and ingest goes on as before. In enforce mode the blocked postings are
returned to ingest.py, which skips them, so they never reach requirement creation or the AI
parse.

purge() runs hourly (beat): it clears the text of bench-fit and empty-bench holds after 72 hours,
deletes the decision records past GATE_REJECT_TTL_DAYS, and deletes their stored attachments.
"""

import logging
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.db import run_after_commit
from app.core.errors import DomainError
from app.core.tenancy import TenantContext, cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.integrations.file_storage import get_file_storage
from app.modules.jobs.models import JobKind, JobOrder
from app.modules.matching.bench import marketable_condition
from app.modules.matching.terms import ConsultantTerms
from app.modules.requirements import gate_rules as rules
from app.modules.requirements import gate_settings, service
from app.modules.requirements.models import BLOCKING_STATUSES, GateDecision
from app.modules.requirements.tasks import gate_regate, ingest_postings
from app.modules.sources.models import RawPosting, SourceDailyStats
from app.modules.vendors import service as vendors

logger = logging.getLogger(__name__)

TEXT_HOLD = timedelta(hours=72)


def screen(agency_id: uuid.UUID, raw_posting_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Decide each undecided posting; return the ids blocked now (enforce mode only)."""
    if not raw_posting_ids:
        return set()
    now = service.now()
    blocked: set[uuid.UUID] = set()
    files: list[str] = []
    with tenant_session(agency_id) as db:
        service.lock(db, agency_id)
        settings = gate_settings.load(db.get(Agency, agency_id))
        decided = set(
            db.scalars(
                select(GateDecision.raw_posting_id).where(
                    GateDecision.raw_posting_id.in_(raw_posting_ids)
                )
            )
        )
        todo = [raw_id for raw_id in raw_posting_ids if raw_id not in decided]
        if not todo:
            return set()
        raws = list(
            db.scalars(
                select(RawPosting)
                .where(RawPosting.id.in_(todo))
                .options(selectinload(RawPosting.source))
            )
        )
        order = {raw_id: index for index, raw_id in enumerate(todo)}
        raws.sort(key=lambda raw: order[raw.id])
        consultants = _bench(db)
        known = _open_fingerprints(db, now)
        per_source: dict[uuid.UUID, dict[str, Any]] = {}
        totals: dict[str, int] = {}
        for raw in raws:
            view = rules.view_of(raw, raw.source.adapter)
            reason = rules.decide(
                view,
                now=now,
                max_age_hours=settings.max_age_hours,
                overlap_pct=settings.skill_overlap_pct,
                consultants=consultants,
                known_fingerprints=known,
            )
            stats = per_source.setdefault(
                raw.source_id, {"evaluated": 0, "passed": 0, "reasons": {}}
            )
            stats["evaluated"] += 1
            if reason is None:
                known.setdefault(view.fingerprint, None)  # a later posting in this batch matches it
                stats["passed"] += 1
                continue
            stats["reasons"][reason] = stats["reasons"].get(reason, 0) + 1
            totals[reason] = totals.get(reason, 0) + 1
            status, clear_text = _outcome(settings, reason)
            db.add(
                GateDecision(
                    id=uuid.uuid4(),
                    agency_id=agency_id,
                    source_id=raw.source_id,
                    raw_posting_id=raw.id,
                    fingerprint=view.fingerprint,
                    reason=reason,
                    status=status,
                    mode=settings.mode,
                    decided_at=now,
                    expires_at=now + timedelta(days=get_settings().gate_reject_ttl_days),
                )
            )
            if settings.mode != "enforce":
                continue  # observe: the posting is ingested as before
            blocked.add(raw.id)
            if reason == rules.REASON_DUPLICATE:
                _attach_vendor(db, view)
            if clear_text:
                files += clear_posting_text(raw, now)
        _record_counts(db, agency_id, now, per_source)
        log_activity(
            db,
            actor=Actor.system(),
            action="requirement.gate",
            entity_type="agency",
            entity_id=agency_id,
            metadata={
                "mode": settings.mode,
                "evaluated": len(raws),
                "passed": sum(stats["passed"] for stats in per_source.values()),
                "blocked": totals,
            },
        )
        db.commit()
    _delete_files(files)
    return blocked


def purge(agency_id: uuid.UUID, now: datetime | None = None) -> int:
    """Clear held and bench-fit text past 72 hours; delete decision records past their TTL."""
    now = now or service.now()
    files: list[str] = []
    with tenant_session(agency_id) as db:
        service.lock(db, agency_id)
        held = list(
            db.scalars(
                select(RawPosting)
                .join(GateDecision, GateDecision.raw_posting_id == RawPosting.id)
                .where(
                    GateDecision.status.in_(BLOCKING_STATUSES),
                    GateDecision.reason.in_(sorted(rules.KEEP_TEXT_REASONS)),
                    GateDecision.decided_at < now - TEXT_HOLD,
                    RawPosting.text_cleared_at.is_(None),
                )
            )
        )
        for raw in held:
            files += clear_posting_text(raw, now)
        deleted = (
            db.execute(
                delete(GateDecision).where(
                    GateDecision.agency_id == agency_id, GateDecision.expires_at < now
                )
            ).rowcount
            or 0
        )
        if held or deleted:
            log_activity(
                db,
                actor=Actor.system(),
                action="requirement.gate_purged",
                entity_type="agency",
                entity_id=agency_id,
                metadata={"texts_cleared": len(held), "decisions_deleted": deleted},
            )
        db.commit()
    _delete_files(files)
    return len(held) + deleted


def queue_regate(db: Session, agency_id: uuid.UUID) -> None:
    """Re-check held and bench-fit postings once `db` commits (a consultant joined the bench)."""
    run_after_commit(db, lambda: gate_regate.delay(str(agency_id)))


def regate(agency_id: uuid.UUID) -> int:
    """BS8b: release held and bench-fit postings whose text is still kept (72 h) and that the
    bench now fits. A released posting loses its decision and goes to the intake again. Postings
    that still fail keep their original decision, so the 72 h window is not extended."""
    now = service.now()
    with tenant_session(agency_id) as db:
        service.lock(db, agency_id)
        settings = gate_settings.load(db.get(Agency, agency_id))
        if settings.mode != "enforce":
            return 0  # observe mode never holds anything
        held = db.execute(
            select(GateDecision, RawPosting)
            .join(RawPosting, RawPosting.id == GateDecision.raw_posting_id)
            .options(selectinload(RawPosting.source))
            .where(
                GateDecision.status.in_(BLOCKING_STATUSES),
                GateDecision.reason.in_(sorted(rules.KEEP_TEXT_REASONS)),
                GateDecision.decided_at >= now - TEXT_HOLD,
                RawPosting.text_cleared_at.is_(None),
            )
        ).all()
        if not held:
            return 0
        consultants = _bench(db)
        known = _open_fingerprints(db, now)
        released = 0
        for decision, raw in held:
            view = rules.view_of(raw, raw.source.adapter)
            reason = rules.decide(
                view,
                now=now,
                max_age_hours=settings.max_age_hours,
                overlap_pct=settings.skill_overlap_pct,
                consultants=consultants,
                known_fingerprints=known,
            )
            if reason is not None:
                continue
            known.setdefault(view.fingerprint, None)
            db.delete(decision)
            released += 1
        if released:
            # The intake makes the released postings (same enqueue as ingest.queue, which imports
            # this module, so it can't be called from here).
            run_after_commit(db, lambda: ingest_postings.delay(str(agency_id)))
            log_activity(
                db,
                actor=Actor.system(),
                action="requirement.gate_regated",
                entity_type="agency",
                entity_id=agency_id,
                metadata={"released": released},
            )
        db.commit()
    return released


def purge_all() -> int:
    """Beat task body: the purge for every agency."""
    found = cross_tenant_lookup("lookup_all_agencies")
    total = 0
    for agency_id in found.agency_ids if found else []:
        try:
            total += purge(agency_id)
        except Exception:
            logger.exception("the requirement gate purge for agency %s failed", agency_id)
    return total


def clear_posting_text(raw: RawPosting, now: datetime) -> list[str]:
    """Remove a posting's text and sender details (the row stays, as a text-free dedupe key).
    Returns the stored attachment keys, which the caller deletes once the transaction commits."""
    keys = [raw.file_key] if raw.file_key else []
    raw.body = ""
    raw.title = None
    raw.company = None
    raw.location_text = None
    raw.url = None
    raw.sender_email = None
    raw.sender_name = None
    raw.raw = {}
    raw.file_key = None
    raw.text_cleared_at = now
    return keys


def _outcome(settings: gate_settings.BenchGateSettings, reason: str) -> tuple[str, bool]:
    """(status, clear the text now?) for a blocked posting. Observe mode records 'observed'."""
    if settings.mode != "enforce":
        return "observed", False
    if reason == rules.REASON_EMPTY_BENCH:
        return ("held" if settings.hold_on_empty_bench else "rejected"), False
    if reason == rules.REASON_NO_BENCH_FIT:
        return "rejected", False
    return "rejected", True


def _bench(db: Session) -> list[rules.BenchConsultant]:
    consultants = db.scalars(select(Candidate).where(marketable_condition())).all()
    return [
        rules.BenchConsultant(
            terms=ConsultantTerms.from_candidate(candidate),
            skills=rules.skill_keys(candidate.skills),
        )
        for candidate in consultants
    ]


def _open_fingerprints(db: Session, now: datetime) -> dict[str, uuid.UUID | None]:
    """Fingerprint → the group a duplicate joins, for open requirements the gate has seen."""
    rows = db.execute(
        select(JobOrder.gate_fingerprint, JobOrder.dedupe_group_id, JobOrder.id).where(
            JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT,
            JobOrder.gate_fingerprint.is_not(None),
            JobOrder.received_at >= now - service.DEDUPE_WINDOW,
            service.is_open(),
        )
    ).all()
    return {fingerprint: group or job_id for fingerprint, group, job_id in rows}


def _attach_vendor(db: Session, view: rules.PostingView) -> None:
    """A duplicate still names its vendor: the vendor is recorded, the requirement is not."""
    vendors.find_or_create(
        db,
        actor=Actor.system(),
        company=view.vendor_company,
        domain=view.vendor_domain,
        contact_name=view.contact_name,
        contact_email=view.contact_email,
    )


def _record_counts(
    db: Session, agency_id: uuid.UUID, now: datetime, per_source: dict[uuid.UUID, dict[str, Any]]
) -> None:
    day: date = now.date()
    for source_id, stats in per_source.items():
        row = db.scalar(
            select(SourceDailyStats).where(
                SourceDailyStats.source_id == source_id, SourceDailyStats.day == day
            )
        )
        if row is None:
            row = SourceDailyStats(
                id=uuid.uuid4(),
                agency_id=agency_id,
                source_id=source_id,
                day=day,
                evaluated=0,
                passed=0,
                rejected={},
            )
            db.add(row)
        row.evaluated += stats["evaluated"]
        row.passed += stats["passed"]
        merged = dict(row.rejected or {})
        for reason, count in stats["reasons"].items():
            merged[reason] = merged.get(reason, 0) + count
        row.rejected = merged


def _delete_files(keys: list[str]) -> None:
    if not keys:
        return
    storage = get_file_storage()
    for key in keys:
        try:
            storage.delete(key)
        except Exception:
            logger.exception("could not delete the stored attachment %s", key)


def settings_view(tenant: TenantContext) -> gate_settings.BenchGateSettings:
    return gate_settings.load(tenant.db.get(Agency, tenant.agency_id))


def update_settings(
    tenant: TenantContext, changes: dict[str, Any]
) -> gate_settings.BenchGateSettings:
    """Owner or admin: change the gate settings. Every change is an activity row (rule 2)."""
    db = tenant.db
    agency = db.scalar(select(Agency).where(Agency.id == tenant.agency_id).with_for_update())
    assert agency is not None
    before = gate_settings.load(agency)
    try:
        after = gate_settings.BenchGateSettings.model_validate(before.model_dump() | changes)
    except ValidationError as exc:
        raise DomainError(exc.errors()[0]["msg"].removeprefix("Value error, ")) from None
    gate_settings.store(agency, after)
    log_activity(
        db,
        actor=tenant.actor,
        action="requirement.gate_settings_changed",
        entity_type="agency",
        entity_id=agency.id,
        metadata={"before": before.model_dump(), "after": after.model_dump()},
    )
    db.commit()
    return after
