"""Matching: starting runs, the ranked list, and a recruiter's decisions. No HTTP here.

The run itself is in pipeline.py (a Celery task). Runs start when a job is activated or made
active again (jobs/service.py calls queue_run), or when a recruiter asks.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.db import run_after_commit
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder, JobStatus
from app.modules.matching.filters import JobCriteria
from app.modules.matching.models import (
    ContactChannel,
    Match,
    MatchRun,
    MatchStatus,
    RejectionReason,
    RunStatus,
    RunTrigger,
)
from app.modules.matching.schemas import MatchContactIn, MatchUpdateIn

# A queued run whose task was lost (e.g. the broker restarted) is replaced after this.
STUCK_AFTER = timedelta(minutes=15)
MATCHABLE = frozenset({JobStatus.ACTIVE, JobStatus.ON_HOLD})
_DECISION_ACTIONS = {
    MatchStatus.NEW: "match.reset",
    MatchStatus.SHORTLISTED: "match.shortlisted",
    MatchStatus.REJECTED: "match.rejected",
}


def _now() -> datetime:
    return datetime.now(UTC)


def enqueue_run(db: Session, agency_id: uuid.UUID, run_id: uuid.UUID) -> None:
    from app.modules.matching.tasks import run_matching

    args = (str(agency_id), str(run_id))
    run_after_commit(db, lambda: run_matching.delay(*args))


def latest_run(db: Session, job_id: uuid.UUID, *, completed: bool = False) -> MatchRun | None:
    stmt = select(MatchRun).where(MatchRun.job_id == job_id)
    if completed:
        stmt = stmt.where(MatchRun.status == RunStatus.COMPLETED)
    return db.scalar(stmt.order_by(MatchRun.created_at.desc(), MatchRun.id.desc()).limit(1))


def queue_run(
    db: Session,
    *,
    agency_id: uuid.UUID,
    job: JobOrder,
    trigger: RunTrigger,
    actor: Actor,
    user_id: uuid.UUID | None = None,
) -> MatchRun | None:
    """Add a queued run, started after the caller commits. None if one is already queued.

    The caller holds a lock on the job, so two requests can't both queue a run."""
    queued = list(
        db.scalars(
            select(MatchRun).where(MatchRun.job_id == job.id, MatchRun.status == RunStatus.QUEUED)
        )
    )
    if any(run.created_at > _now() - STUCK_AFTER for run in queued):
        return None
    for stuck in queued:
        stuck.status = RunStatus.FAILED
        stuck.error = "The run didn't finish in time."
        stuck.completed_at = _now()
    run = MatchRun(id=uuid.uuid4(), job_id=job.id, trigger=trigger, requested_by_user_id=user_id)
    db.add(run)
    log_activity(
        db,
        actor=actor,
        action="match_run.requested",
        entity_type="match_run",
        entity_id=run.id,
        metadata={"job_id": job.id, "trigger": trigger},
    )
    enqueue_run(db, agency_id, run.id)
    return run


def request_run(tenant: TenantContext, job_id: uuid.UUID) -> MatchRun:
    db = tenant.db
    job = db.scalar(select(JobOrder).where(JobOrder.id == job_id).with_for_update())
    if job is None:
        raise NotFoundError("Job not found.")
    if job.status not in MATCHABLE:
        if job.status is JobStatus.DRAFT:
            raise ConflictError("Activate the job to match candidates.")
        raise ConflictError(f"A {job.status.value} job isn't matched any more.")
    run = queue_run(
        db,
        agency_id=tenant.agency_id,
        job=job,
        trigger=RunTrigger.MANUAL,
        actor=tenant.actor,
        user_id=tenant.user_id,
    )
    if run is None:
        raise ConflictError("Matching is already running for this job.")
    db.commit()
    return run


@dataclass
class MatchList:
    run: MatchRun | None
    stale: bool
    counts: dict[str, int]
    items: list[Match]
    total: int


def _matches(job_id: uuid.UUID) -> Select[tuple[Match]]:
    return select(Match).where(Match.job_id == job_id)


def list_matches(
    tenant: TenantContext,
    job_id: uuid.UUID,
    *,
    statuses: list[MatchStatus],
    limit: int,
    offset: int,
) -> MatchList:
    db = tenant.db
    job = db.get(JobOrder, job_id)
    if job is None:
        raise NotFoundError("Job not found.")
    counts = {status.value: 0 for status in MatchStatus}
    for status, count in db.execute(
        select(Match.status, func.count()).where(Match.job_id == job_id).group_by(Match.status)
    ):
        counts[status.value] = count
    stmt = _matches(job_id)
    if statuses:
        stmt = stmt.where(Match.status.in_(statuses))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.options(selectinload(Match.candidate), selectinload(Match.decided_by))
        .order_by(Match.rank.asc().nulls_last(), Match.score.desc(), Match.id)
        .limit(limit)
        .offset(offset)
    )
    done = latest_run(db, job_id, completed=True)
    stale = done is not None and done.inputs_sha256 != JobCriteria.from_job(job).fingerprint()
    return MatchList(latest_run(db, job_id), stale, counts, list(items), total)


def _locked_match(db: Session, match_id: uuid.UUID) -> Match:
    match = db.scalar(
        select(Match)
        .where(Match.id == match_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if match is None:
        raise NotFoundError("Match not found.")
    if match.status is MatchStatus.APPLIED:
        raise ConflictError("This consultant was applied; follow it up in Submissions.")
    return match


def mark_applied(db: Session, *, job_id: uuid.UUID, candidate_id: uuid.UUID) -> None:
    """The consultant's submission for this job went out (BS5): their match leaves the ranked
    list. The caller logs the submission and commits; there may be no match at all."""
    match = db.scalar(
        select(Match)
        .where(Match.job_id == job_id, Match.candidate_id == candidate_id)
        .with_for_update()
    )
    if match is not None and match.status is not MatchStatus.APPLIED:
        match.status = MatchStatus.APPLIED
        match.rejection_reason, match.rejection_note = None, None


def _get(db: Session, match_id: uuid.UUID) -> Match:
    match = db.scalar(
        select(Match)
        .where(Match.id == match_id)
        .options(selectinload(Match.candidate), selectinload(Match.decided_by))
        .execution_options(populate_existing=True)
    )
    if match is None:
        raise NotFoundError("Match not found.")
    return match


def _job_title(db: Session, job_id: uuid.UUID) -> str | None:
    return db.scalar(select(JobOrder.title).where(JobOrder.id == job_id))


def update_match(tenant: TenantContext, match_id: uuid.UUID, data: MatchUpdateIn) -> Match:
    """Shortlist, reject (with a reason) or move back to new."""
    db = tenant.db
    match = _locked_match(db, match_id)
    status = MatchStatus(data.status)
    reason, note = data.rejection_reason, data.rejection_note or None
    if status is MatchStatus.REJECTED:
        if reason is None:
            raise DomainError("Choose why the candidate isn't a fit.")
        if reason is RejectionReason.OTHER and not note:
            raise DomainError("Add a note saying why the candidate isn't a fit.")
    else:
        reason, note = None, None
    if (match.status, match.rejection_reason, match.rejection_note) == (status, reason, note):
        return _get(db, match.id)
    match.status = status
    match.rejection_reason, match.rejection_note = reason, note
    match.decided_by_user_id = tenant.user_id
    match.decided_at = _now()
    log_activity(
        db,
        actor=tenant.actor,
        action=_DECISION_ACTIONS[status],
        entity_type="match",
        entity_id=match.id,
        metadata={
            "job_id": match.job_id,
            "job_title": _job_title(db, match.job_id),
            "candidate_id": match.candidate_id,
            "reason": reason,
        },
    )
    db.commit()
    return _get(db, match.id)


def mark_contacted(tenant: TenantContext, match_id: uuid.UUID, data: MatchContactIn) -> Match:
    """Record that the recruiter reached the candidate outside StaffPilot (C4 adds sending).

    Opt-outs apply here too: an email contact isn't recorded for someone who opted out of
    email, nor an SMS without consent (rule 8)."""
    db = tenant.db
    candidate_id = db.scalar(select(Match.candidate_id).where(Match.id == match_id))
    if candidate_id is None:
        raise NotFoundError("Match not found.")
    # The candidate first, then the match: the order submissions.mark_applied() locks them in.
    candidate = db.scalar(select(Candidate).where(Candidate.id == candidate_id).with_for_update())
    if candidate is None:
        raise NotFoundError("Candidate not found.")
    match = _locked_match(db, match_id)
    channel = data.channel
    if channel is ContactChannel.EMAIL:
        if candidate.email_opt_out:
            raise DomainError("This candidate opted out of email.")
        if not candidate.email:
            raise DomainError("There's no email address on file for this candidate.")
    if channel in (ContactChannel.PHONE, ContactChannel.SMS) and not candidate.phone:
        raise DomainError("There's no phone number on file for this candidate.")
    if channel is ContactChannel.SMS and not candidate.sms_opt_in:
        raise DomainError("This candidate hasn't agreed to text messages.")
    now = _now()
    match.status = MatchStatus.CONTACTED
    match.rejection_reason, match.rejection_note = None, None
    match.contact_channel, match.contacted_at = channel, now
    match.decided_by_user_id, match.decided_at = tenant.user_id, now
    candidate.last_contacted_at = now
    log_activity(
        db,
        actor=tenant.actor,
        action="match.contacted",
        entity_type="match",
        entity_id=match.id,
        metadata={
            "job_id": match.job_id,
            "job_title": _job_title(db, match.job_id),
            "candidate_id": match.candidate_id,
            "channel": channel,
        },
    )
    db.commit()
    return _get(db, match.id)


def job_run_entities(db: Session, job_id: uuid.UUID) -> list[tuple[str, uuid.UUID]]:
    """The job's runs, for its activity timeline."""
    return [
        ("match_run", rid)
        for rid in db.scalars(select(MatchRun.id).where(MatchRun.job_id == job_id))
    ]


def candidate_match_entities(db: Session, candidate_id: uuid.UUID) -> list[tuple[str, uuid.UUID]]:
    """The candidate's matches, for their activity timeline."""
    return [
        ("match", mid)
        for mid in db.scalars(select(Match.id).where(Match.candidate_id == candidate_id))
    ]
