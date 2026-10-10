"""The recruiter view's current state (C7): my open jobs and what is waiting on me. No HTTP here.

These are live lists, so the date range doesn't apply; the client and job filters do. "Mine" is
`f.recruiter_id`: the jobs that recruiter owns and the conversations they last wrote in.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.modules.analytics import metrics, schemas
from app.modules.analytics.filters import Filters
from app.modules.candidates.models import Candidate
from app.modules.clients.models import Client
from app.modules.jobs.models import JobOrder, JobStatus
from app.modules.matching.models import Match, MatchStatus
from app.modules.outreach.models import Direction, OutreachMessage, OutreachThread
from app.modules.submissions.models import Submission, SubmissionStatus

LIST_LIMIT = 25
MAX_JOBS = 200
MINE = (JobStatus.DRAFT, JobStatus.ACTIVE, JobStatus.ON_HOLD)


def _hours(now: datetime, since: datetime) -> int:
    return max(0, int((now - since).total_seconds() // 3600))


def _counts(db: Session, stmt: Any) -> dict[uuid.UUID, int]:
    return {job_id: count for job_id, count in db.execute(stmt)}


def my_jobs(
    db: Session, f: Filters, *, now: datetime, limit: int | None = MAX_JOBS
) -> list[schemas.MyJobOut]:
    """Open jobs the recruiter owns, oldest first, with each job's funnel counts (all time)."""
    jobs = db.execute(
        select(JobOrder.id, JobOrder.title, Client.name, JobOrder.status, JobOrder.received_at)
        .outerjoin(Client, Client.id == JobOrder.client_id)
        .where(*f.job_conditions(), JobOrder.status.in_(MINE))
        .order_by(JobOrder.received_at, JobOrder.id)
        .limit(limit)
    ).all()
    ids = [row[0] for row in jobs]
    stages = metrics.funnel_by_job(db, f.everything(), ids)
    to_review = _counts(
        db,
        select(Match.job_id, func.count())
        .where(Match.job_id.in_(ids), Match.status == MatchStatus.NEW, Match.rank.is_not(None))
        .group_by(Match.job_id),
    )
    pending = _counts(
        db,
        select(Submission.job_id, func.count())
        .where(Submission.job_id.in_(ids), Submission.status == SubmissionStatus.PENDING_APPROVAL)
        .group_by(Submission.job_id),
    )
    return [
        schemas.MyJobOut(
            id=job_id,
            title=title,
            client=client,
            status=JobStatus(status).value,
            received_at=received,
            hours_open=_hours(now, received),
            stages={key: stages.get(job_id, {}).get(key, 0) for key, _ in metrics.STAGES},
            matches_to_review=to_review.get(job_id, 0),
            pending_submittals=pending.get(job_id, 0),
        )
        for job_id, title, client, status, received in jobs
    ]


def waiting_submittals(
    db: Session, f: Filters, limit: int | None = LIST_LIMIT
) -> schemas.QueueSubmittalsOut:
    """Submittals pending approval on jobs the recruiter owns."""
    base = (
        select(Submission.id)
        .join(JobOrder, JobOrder.id == Submission.job_id)
        .where(*f.job_conditions(), Submission.status == SubmissionStatus.PENDING_APPROVAL)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(
        select(
            Submission.id,
            Candidate.full_name,
            JobOrder.id,
            JobOrder.title,
            Client.name,
            Submission.status_changed_at,
        )
        .join(JobOrder, JobOrder.id == Submission.job_id)
        .join(Candidate, Candidate.id == Submission.candidate_id)
        .outerjoin(Client, Client.id == JobOrder.client_id)
        .where(*f.job_conditions(), Submission.status == SubmissionStatus.PENDING_APPROVAL)
        .order_by(Submission.status_changed_at, Submission.id)
        .limit(limit)
    )
    return schemas.QueueSubmittalsOut(
        total=total,
        items=[
            schemas.QueueSubmittalOut(
                id=sid,
                candidate=name,
                job_id=job_id,
                job_title=title,
                client=client,
                waiting_since=since,
            )
            for sid, name, job_id, title, client, since in rows
        ],
    )


def replies_to_answer(
    db: Session, f: Filters, limit: int | None = LIST_LIMIT
) -> schemas.QueueRepliesOut:
    """Conversations that need a reply and that the recruiter last wrote in. The job is the one
    the latest reply was about, which is what the client and job filters apply to."""
    me = OutreachThread.owner_user_id == f.recruiter_id
    waiting = select(OutreachThread.id).where(OutreachThread.needs_reply.is_(True), me)
    m = OutreachMessage
    latest = (
        select(m.thread_id, m.job_id)
        .where(m.direction == Direction.INBOUND, m.thread_id.in_(waiting))
        .ext(distinct_on(m.thread_id))
        .order_by(m.thread_id, m.created_at.desc())
        .subquery()
    )
    narrowed = f.client_id is not None or f.job_id is not None
    stmt = (
        select(
            OutreachThread.id,
            Candidate.full_name,
            OutreachThread.channel,
            JobOrder.id,
            JobOrder.title,
            OutreachThread.last_label,
            OutreachThread.last_inbound_at,
        )
        .outerjoin(latest, latest.c.thread_id == OutreachThread.id)
        .outerjoin(Candidate, Candidate.id == OutreachThread.candidate_id)
        .where(OutreachThread.needs_reply.is_(True), me)
    )
    if narrowed:
        stmt = stmt.join(JobOrder, JobOrder.id == latest.c.job_id).where(
            *f.job_conditions(owner=False)
        )
    else:
        stmt = stmt.outerjoin(JobOrder, JobOrder.id == latest.c.job_id)
    counted = stmt.with_only_columns(OutreachThread.id).subquery()
    total = db.scalar(select(func.count()).select_from(counted)) or 0
    rows = db.execute(stmt.order_by(OutreachThread.last_inbound_at, OutreachThread.id).limit(limit))
    return schemas.QueueRepliesOut(
        total=total,
        items=[
            schemas.QueueReplyOut(
                thread_id=thread_id,
                candidate=name,
                channel=channel.value,
                job_id=job_id,
                job_title=title,
                label=label.value if label else None,
                last_inbound_at=last,
            )
            for thread_id, name, channel, job_id, title, label, last in rows
        ],
    )


def matches_to_review(
    db: Session, f: Filters, limit: int | None = LIST_LIMIT
) -> schemas.QueueMatchesOut:
    """Ranked matches nobody has decided yet, per active job the recruiter owns."""
    rows = db.execute(
        select(JobOrder.id, JobOrder.title, Client.name, func.count(), func.max(Match.score))
        .select_from(Match)
        .join(JobOrder, JobOrder.id == Match.job_id)
        .outerjoin(Client, Client.id == JobOrder.client_id)
        .where(
            *f.job_conditions(),
            JobOrder.status == JobStatus.ACTIVE,
            Match.status == MatchStatus.NEW,
            Match.rank.is_not(None),
        )
        .group_by(JobOrder.id, JobOrder.title, Client.name)
        .order_by(func.count().desc(), JobOrder.title, JobOrder.id)
    ).all()
    return schemas.QueueMatchesOut(
        total=sum(row[3] for row in rows),
        items=[
            schemas.QueueMatchOut(
                job_id=job_id, job_title=title, client=client, to_review=count, best_score=best
            )
            for job_id, title, client, count, best in rows[:limit]
        ],
    )


def queue(db: Session, f: Filters, limit: int | None = LIST_LIMIT) -> schemas.QueueOut:
    return schemas.QueueOut(
        submittals=waiting_submittals(db, f, limit),
        replies=replies_to_answer(db, f, limit),
        matches=matches_to_review(db, f, limit),
    )
