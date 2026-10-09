"""Hotlists: queueing runs, the recruiter's view of their consultants, one consultant's list,
and a recruiter's decisions. No HTTP here.

Runs are queued in batches (pipeline.py ranks a batch in one task):
- every morning for the whole marketable bench (tasks.daily, from Celery beat);
- when a job order or requirement is matched (matching/pipeline.py calls on_job_matched). The
  batch waits NEW_JOB_DELAY, so a source run that brings in many requirements refreshes once;
- when a recruiter refreshes one consultant or the whole bench.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, Select, and_, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, selectinload

from app.core.db import run_after_commit
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext, cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.access import recruiting_allowed
from app.modules.candidates import normalize
from app.modules.candidates import service as candidates
from app.modules.candidates.models import BenchStatus, Candidate
from app.modules.hotlists import pipeline, rerank
from app.modules.hotlists.models import HotlistItem, HotlistRun, HotlistTrigger, ItemStatus
from app.modules.hotlists.schemas import HotlistItemUpdateIn
from app.modules.jobs.models import JobKind, JobOrder
from app.modules.matching import bench, terms
from app.modules.matching.models import RejectionReason, RunStatus
from app.modules.matching.pipeline import load_facts
from app.modules.matching.terms import ConsultantTerms

logger = logging.getLogger(__name__)

# A queued run whose task was lost (e.g. the broker restarted) is replaced after this.
STUCK_AFTER = timedelta(minutes=15)
# Jobs matched within this long of each other share one refresh.
NEW_JOB_DELAY = timedelta(minutes=2)
# Jobs shown per consultant on the recruiter's overview.
OVERVIEW_TOP = 5
_DECISION_ACTIONS = {
    ItemStatus.NEW: "hotlist_item.reset",
    ItemStatus.SHORTLISTED: "hotlist_item.shortlisted",
    ItemStatus.REJECTED: "hotlist_item.rejected",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _enqueue(db: Session, agency_id: uuid.UUID, batch_id: uuid.UUID, delay: timedelta) -> None:
    from app.modules.hotlists.tasks import generate

    args = (str(agency_id), str(batch_id))
    seconds = int(delay.total_seconds())
    run_after_commit(db, lambda: generate.apply_async(args=args, countdown=seconds))


def _waiting(db: Session, now: datetime) -> list[HotlistRun]:
    """Queued runs, after failing the stuck ones (their task was lost)."""
    waiting = []
    for run in db.scalars(select(HotlistRun).where(HotlistRun.status == RunStatus.QUEUED)):
        if run.created_at > now - STUCK_AFTER:
            waiting.append(run)
            continue
        run.status = RunStatus.FAILED
        run.error = "The run didn't finish in time."
        run.completed_at = now
    return waiting


@dataclass
class Batch:
    id: uuid.UUID
    runs: list[HotlistRun]


def queue_batch(
    db: Session,
    *,
    agency_id: uuid.UUID,
    trigger: HotlistTrigger,
    actor: Actor,
    user_id: uuid.UUID | None = None,
    candidate_ids: list[uuid.UUID] | None = None,
    delay: timedelta = timedelta(0),
) -> Batch | None:
    """Queue a run for each marketable consultant (or those in candidate_ids), started
    `delay` after the caller commits. None when there's nobody to rank."""
    stmt = select(Candidate.id).where(bench.marketable_condition())
    if candidate_ids is not None:
        stmt = stmt.where(Candidate.id.in_(candidate_ids))
    ids = sorted(db.scalars(stmt))
    if not ids:
        return None
    batch_id = uuid.uuid4()
    runs = [
        HotlistRun(
            id=uuid.uuid4(),
            candidate_id=candidate_id,
            batch_id=batch_id,
            trigger=trigger,
            requested_by_user_id=user_id,
        )
        for candidate_id in ids
    ]
    db.add_all(runs)
    log_activity(
        db,
        actor=actor,
        action="hotlists.requested",
        entity_type="hotlist_batch",
        entity_id=batch_id,
        metadata={"trigger": trigger, "consultants": len(ids)},
    )
    _enqueue(db, agency_id, batch_id, delay)
    return Batch(batch_id, runs)


def _pending_refresh(waiting: list[HotlistRun], now: datetime) -> bool:
    """A whole-bench batch that hasn't started yet (it will see anything committed now)."""
    return any(run.created_at > now - NEW_JOB_DELAY for run in waiting)


def on_job_matched(db: Session, *, agency_id: uuid.UUID, job_id: uuid.UUID) -> None:
    """A job's match run finished: refresh the hotlists so the job is ranked for the bench.
    Called inside the run's transaction; the batch starts NEW_JOB_DELAY after it commits."""
    now = _now()
    job = db.get(JobOrder, job_id)
    if job is None or not terms.is_open(job, now):
        return
    if _pending_refresh(_waiting(db, now), now):
        return
    queue_batch(
        db,
        agency_id=agency_id,
        trigger=HotlistTrigger.NEW_JOB,
        actor=Actor.system(),
        delay=NEW_JOB_DELAY,
    )


def request_refresh(tenant: TenantContext) -> Batch:
    """Refresh every marketable consultant's hotlist now."""
    db, now = tenant.db, _now()
    if _pending_refresh(_waiting(db, now), now):
        raise ConflictError("The hotlists are already being refreshed.")
    batch = queue_batch(
        db,
        agency_id=tenant.agency_id,
        trigger=HotlistTrigger.MANUAL,
        actor=tenant.actor,
        user_id=tenant.user_id,
    )
    if batch is None:
        raise ConflictError("Nobody on the bench is being marketed.")
    db.commit()
    return batch


def _consultant(db: Session, candidate_id: uuid.UUID, *, lock: bool = False) -> Candidate:
    stmt = (
        select(Candidate)
        .where(Candidate.id == candidate_id, Candidate.is_bench.is_(True))
        .options(selectinload(Candidate.marketing_owner))
    )
    candidate = db.scalar(stmt.with_for_update() if lock else stmt)
    if candidate is None:
        raise NotFoundError("Consultant not found on the bench.")
    return candidate


def request_consultant_refresh(tenant: TenantContext, candidate_id: uuid.UUID) -> HotlistRun:
    db, now = tenant.db, _now()
    candidate = _consultant(db, candidate_id, lock=True)
    if not bench.is_marketable(candidate):
        status = (candidate.bench_status or BenchStatus.ON_BENCH).value.replace("_", " ")
        raise ConflictError(f"Hotlists are for consultants being marketed; this one is {status}.")
    if any(run.candidate_id == candidate_id for run in _waiting(db, now)):
        raise ConflictError("This hotlist is already being refreshed.")
    batch = queue_batch(
        db,
        agency_id=tenant.agency_id,
        trigger=HotlistTrigger.MANUAL,
        actor=tenant.actor,
        user_id=tenant.user_id,
        candidate_ids=[candidate_id],
    )
    if batch is None:  # checked above; the lock keeps it marketable
        raise ConflictError("This consultant can't be ranked right now.")
    db.commit()
    return batch.runs[0]


def queue_daily() -> int:
    """The morning run: a batch for every agency with a bench to market. Returns how many."""
    found = cross_tenant_lookup("lookup_bench_agencies")
    queued = 0
    for agency_id in found.agency_ids if found else []:
        try:
            with tenant_session(agency_id) as db:
                _waiting(db, _now())  # fail yesterday's stuck runs
                if queue_batch(
                    db, agency_id=agency_id, trigger=HotlistTrigger.SCHEDULE, actor=Actor.system()
                ):
                    queued += 1
                db.commit()
        except Exception:
            logger.exception("queueing the daily hotlists for agency %s failed", agency_id)
    return queued


# --- reading ---


def _open_condition(now: datetime, requirements_only: bool) -> ColumnElement[bool]:
    # A user who can't use Recruitment sees requirements only, not client job orders.
    open_job = terms.open_condition(now)
    if requirements_only:
        return and_(open_job, JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT)
    return open_job


def _open_items(now: datetime, requirements_only: bool) -> Select[tuple[HotlistItem]]:
    """Items whose job is still open (a closed or expired job drops off every list)."""
    return (
        select(HotlistItem)
        .join(JobOrder, JobOrder.id == HotlistItem.job_id)
        .where(_open_condition(now, requirements_only))
    )


def _counts(
    db: Session, candidate_ids: list[uuid.UUID], now: datetime, requirements_only: bool
) -> dict[uuid.UUID, dict[str, int]]:
    counts = {cid: {status.value: 0 for status in ItemStatus} for cid in candidate_ids}
    rows = db.execute(
        select(HotlistItem.candidate_id, HotlistItem.status, func.count())
        .join(JobOrder, JobOrder.id == HotlistItem.job_id)
        .where(HotlistItem.candidate_id.in_(candidate_ids), _open_condition(now, requirements_only))
        .group_by(HotlistItem.candidate_id, HotlistItem.status)
    )
    for candidate_id, status, count in rows:
        counts[candidate_id][status.value] = count
    return counts


def _latest_runs(
    db: Session, candidate_ids: list[uuid.UUID], *, completed: bool = False
) -> dict[uuid.UUID, HotlistRun]:
    stmt = (
        select(HotlistRun)
        .where(HotlistRun.candidate_id.in_(candidate_ids))
        .ext(distinct_on(HotlistRun.candidate_id))
        .order_by(HotlistRun.candidate_id, HotlistRun.created_at.desc(), HotlistRun.id.desc())
    )
    if completed:
        stmt = stmt.where(HotlistRun.status == RunStatus.COMPLETED)
    return {run.candidate_id: run for run in db.scalars(stmt)}


def _with_job(stmt: Select[tuple[HotlistItem]]) -> Select[tuple[HotlistItem]]:
    job = selectinload(HotlistItem.job)
    return stmt.options(
        job.selectinload(JobOrder.client),
        job.selectinload(JobOrder.vendor),
        selectinload(HotlistItem.decided_by),
    )


@dataclass
class ConsultantSummary:
    candidate: Candidate
    run: HotlistRun | None
    counts: dict[str, int]
    top: list[HotlistItem]


@dataclass
class Overview:
    items: list[ConsultantSummary]
    total: int
    refreshing: bool


def list_hotlists(
    tenant: TenantContext, *, owner: str | None, q: str | None, limit: int, offset: int
) -> Overview:
    """The recruiter's view: each marketable consultant with the top of their hotlist."""
    db, now = tenant.db, _now()
    only_requirements = not recruiting_allowed(tenant)
    stmt = select(Candidate).where(bench.marketable_condition())
    if owner == "me":
        stmt = stmt.where(Candidate.marketing_owner_user_id == tenant.user_id)
    elif owner == "unassigned":
        stmt = stmt.where(Candidate.marketing_owner_user_id.is_(None))
    elif owner:
        try:
            stmt = stmt.where(Candidate.marketing_owner_user_id == uuid.UUID(owner))
        except ValueError:
            raise DomainError("owner must be a user id, 'me' or 'unassigned'.") from None
    text = normalize.clean_text(q, 200)
    if text:
        stmt = stmt.where(candidates.keyword_condition(text))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    people = list(
        db.scalars(
            stmt.options(selectinload(Candidate.marketing_owner))
            .order_by(Candidate.bench_since, Candidate.name_key, Candidate.id)
            .limit(limit)
            .offset(offset)
        )
    )
    ids = [c.id for c in people]
    runs = _latest_runs(db, ids)
    counts = _counts(db, ids, now, only_requirements)
    ranked = (
        _open_items(now, only_requirements)
        .where(
            HotlistItem.candidate_id.in_(ids),
            HotlistItem.rank.is_not(None),
            HotlistItem.rank <= OVERVIEW_TOP,
            HotlistItem.status != ItemStatus.REJECTED,
        )
        .order_by(HotlistItem.candidate_id, HotlistItem.rank)
    )
    top: dict[uuid.UUID, list[HotlistItem]] = {cid: [] for cid in ids}
    for item in db.scalars(_with_job(ranked)):
        top[item.candidate_id].append(item)
    # Any run still queued (and not stuck), including a new-jobs batch waiting out its delay:
    # the page keeps reloading until it has run.
    refreshing = bool(
        db.scalar(
            select(func.count()).where(
                HotlistRun.status == RunStatus.QUEUED, HotlistRun.created_at > now - STUCK_AFTER
            )
        )
    )
    return Overview(
        [ConsultantSummary(c, runs.get(c.id), counts[c.id], top[c.id]) for c in people],
        total,
        refreshing,
    )


@dataclass
class Hotlist:
    candidate: Candidate
    run: HotlistRun | None
    stale: bool
    counts: dict[str, int]
    items: list[HotlistItem]
    total: int


def _fingerprint(db: Session, candidate: Candidate) -> str:
    facts, names = load_facts(db, None, [candidate.id], {})
    section = rerank.consultant_section(facts[0], names.get(candidate.id, ())) if facts else ""
    return pipeline.consultant_fingerprint(section, ConsultantTerms.from_candidate(candidate))


def consultant_hotlist(
    tenant: TenantContext,
    candidate_id: uuid.UUID,
    *,
    statuses: list[ItemStatus],
    limit: int,
    offset: int,
) -> Hotlist:
    """One consultant's list: listed jobs by rank, then decided ones that dropped off."""
    db, now = tenant.db, _now()
    candidate = _consultant(db, candidate_id)
    only_requirements = not recruiting_allowed(tenant)
    stmt = _open_items(now, only_requirements).where(HotlistItem.candidate_id == candidate_id)
    if statuses:
        stmt = stmt.where(HotlistItem.status.in_(statuses))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        _with_job(stmt)
        .order_by(HotlistItem.rank.asc().nulls_last(), HotlistItem.score.desc(), HotlistItem.id)
        .limit(limit)
        .offset(offset)
    )
    run = _latest_runs(db, [candidate_id]).get(candidate_id)
    done = _latest_runs(db, [candidate_id], completed=True).get(candidate_id)
    stale = done is not None and done.inputs_sha256 != _fingerprint(db, candidate)
    counts = _counts(db, [candidate_id], now, only_requirements)[candidate_id]
    return Hotlist(candidate, run, stale, counts, list(items), total)


# --- decisions ---


def _get_item(db: Session, item_id: uuid.UUID) -> HotlistItem:
    item = db.scalar(
        _with_job(select(HotlistItem).where(HotlistItem.id == item_id)).execution_options(
            populate_existing=True
        )
    )
    if item is None:
        raise NotFoundError("Hotlist item not found.")
    return item


def update_item(
    tenant: TenantContext, item_id: uuid.UUID, data: HotlistItemUpdateIn
) -> HotlistItem:
    """Shortlist, reject (with a reason) or move back to new."""
    db = tenant.db
    item = db.scalar(
        select(HotlistItem)
        .where(HotlistItem.id == item_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if item is None:
        raise NotFoundError("Hotlist item not found.")
    status = ItemStatus(data.status)
    reason, note = data.rejection_reason, data.rejection_note or None
    if status is ItemStatus.REJECTED:
        if reason is None:
            raise DomainError("Choose why the job isn't a fit.")
        if reason is RejectionReason.OTHER and not note:
            raise DomainError("Add a note saying why the job isn't a fit.")
    else:
        reason, note = None, None
    if (item.status, item.rejection_reason, item.rejection_note) == (status, reason, note):
        return _get_item(db, item.id)
    item.status = status
    item.rejection_reason, item.rejection_note = reason, note
    item.decided_by_user_id = tenant.user_id
    item.decided_at = _now()
    log_activity(
        db,
        actor=tenant.actor,
        action=_DECISION_ACTIONS[status],
        entity_type="hotlist_item",
        entity_id=item.id,
        metadata={
            "candidate_id": item.candidate_id,
            "job_id": item.job_id,
            "job_title": db.scalar(select(JobOrder.title).where(JobOrder.id == item.job_id)),
            "reason": reason,
        },
    )
    db.commit()
    return _get_item(db, item.id)
