"""The recruiting numbers (C7). No HTTP here, and no stored metrics: each number is a query over
the core rows (matches, outreach messages, pre-screens, submissions, job orders) and the activity
log, so it moves the moment the work does.

- Funnel: distinct candidate and job pairs that reached each stage in the range. A stage counts
  an event in the range, not a cohort: a candidate matched last month who replied this week
  counts under Replied only, so a stage can exceed the one before it.
- Stage times come from the row the activity describes (it keeps the time and the candidate,
  job, channel and template an activity's metadata may lack); the activity log supplies who
  did the work (work_done).
- Definitions worth knowing:
  - Matched is matches.created_at. A re-run removes undecided matches that fall out of the
    ranking, so a past range's Matched count can shrink; decided matches stay.
  - Contacted is an outreach-kind message sent or delivered (its sent_at), or a `match.contacted`
    activity (a call a recruiter logged). matches.contacted_at is not used: every send stamps
    it, replies and pre-screen links included, and it keeps only the latest contact.
  - Replied is an inbound message about a job. An opt-out or a wrong number is not a reply in this
    sense; one not yet read by the classifier counts.
  - Screened is a completed pre-screen. One that was knocked out, declined or expired is not.
  - Submitted, Interview and Start are the submission's applied_at, interviewed_at and placed_at
    (a withdrawn submittal that went out still counts as submitted).
- A pair is attributed to the job order's owner, the recruiter responsible for it. In the
  per-recruiter table a job with no owner credits whoever made the submittal, and only then
  falls under "Unassigned".
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, String, case, cast, exists, func, or_, select
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql import CompoundSelect, Select

from app.core.security import Role
from app.events.actor import ActorType
from app.events.models import Activity
from app.modules.analytics import schemas
from app.modules.analytics.filters import Filters
from app.modules.auth.models import User
from app.modules.clients.models import Client
from app.modules.jobs.models import JobOrder, JobStatus
from app.modules.matching.models import Match
from app.modules.outreach.models import (
    Direction,
    MessageKind,
    MessageStatus,
    MessageTemplate,
    OutreachMessage,
    ReplyLabel,
)
from app.modules.prescreen.models import Prescreen, PrescreenStatus
from app.modules.submissions.models import Submission, SubmissionStatus

STAGES = (
    ("matched", "Matched"),
    ("contacted", "Contacted"),
    ("replied", "Replied"),
    ("screened", "Screened"),
    ("submitted", "Submitted"),
    ("interview", "Interview"),
    ("start", "Start"),
)
QUICK_SECONDS = 30 * 60
UNSUBMITTED_AFTER = timedelta(hours=24)
ALERT_LIMIT = 100
# A job is still being worked while it is a draft or active.
OPEN_JOBS = (JobStatus.DRAFT, JobStatus.ACTIVE)
RECRUITING_ROLES = (Role.OWNER, Role.ADMIN, Role.RECRUITER)
# What a person's logged actions are grouped as in the work-done table.
WORK_ACTIONS = {
    "messages": ("outreach_message.queued",),
    "matches_reviewed": ("match.shortlisted", "match.rejected", "match.contacted"),
    "submittals_made": ("submittal.created", "submittal.regenerated"),
    "submittals_approved": ("submittal.approved",),
}
_SENT = (MessageStatus.SENT, MessageStatus.DELIVERED)


def _ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _is_reply(message: Any) -> Any:
    """SQL: an inbound message that is an answer. A STOP or a wrong number ends the conversation
    instead; one the classifier hasn't read yet counts."""
    return or_(
        message.label.is_(None),
        message.label.not_in((ReplyLabel.OPT_OUT, ReplyLabel.WRONG_NUMBER)),
    )


# --- Funnel ---------------------------------------------------------------------------------


def _stage_pairs(
    f: Filters, job_ids: list[uuid.UUID] | None = None
) -> dict[str, Select[Any] | CompoundSelect[Any]]:
    """Per stage, a query of the (candidate, job) pairs that reached it in the range."""
    jobs = f.job_conditions()
    if job_ids is not None:
        jobs.append(JobOrder.id.in_(job_ids))

    def pairs(model: Any, *where: Any) -> Select[Any]:
        return (
            select(model.candidate_id, model.job_id)
            .join(JobOrder, JobOrder.id == model.job_id)
            .where(*jobs, model.candidate_id.is_not(None), *where)
        )

    def within(column: Any) -> tuple[Any, Any]:
        return column >= f.start, column < f.end

    message = OutreachMessage
    contacted = pairs(
        message,
        message.direction == Direction.OUTBOUND,
        message.kind == MessageKind.OUTREACH,
        message.status.in_(_SENT),
        *within(message.sent_at),
    ).union(
        # Also a contact a recruiter logged by hand (a call), which has no message. It comes from
        # the activity log: Match.contacted_at is stamped by every send, replies included.
        pairs(
            Match,
            Activity.entity_type == "match",
            Activity.action == "match.contacted",
            *within(Activity.occurred_at),
        ).join(Activity, Activity.entity_id == Match.id)
    )
    return {
        "matched": pairs(Match, *within(Match.created_at)),
        "contacted": contacted,
        "replied": pairs(
            message,
            message.direction == Direction.INBOUND,
            _is_reply(message),
            *within(message.created_at),
        ),
        "screened": pairs(
            Prescreen,
            Prescreen.status == PrescreenStatus.COMPLETED,
            *within(Prescreen.completed_at),
        ),
        "submitted": pairs(Submission, *within(Submission.applied_at)),
        "interview": pairs(Submission, *within(Submission.interviewed_at)),
        "start": pairs(Submission, *within(Submission.placed_at)),
    }


def _distinct(query: Select[Any] | CompoundSelect[Any]) -> Any:
    return (query if isinstance(query, CompoundSelect) else query.distinct()).subquery()


def funnel(db: Session, f: Filters) -> list[schemas.StageOut]:
    stages: list[schemas.StageOut] = []
    previous: int | None = None
    queries = _stage_pairs(f)
    for key, label in STAGES:
        count = db.scalar(select(func.count()).select_from(_distinct(queries[key]))) or 0
        stages.append(
            schemas.StageOut(
                key=key,
                label=label,
                count=count,
                of_previous=_ratio(count, previous) if previous else None,
            )
        )
        previous = count
    return stages


def funnel_by_job(
    db: Session, f: Filters, job_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, int]]:
    """The same stages for each of these job orders."""
    result: dict[uuid.UUID, dict[str, int]] = {}
    for key, query in _stage_pairs(f, job_ids).items():
        sub = _distinct(query)
        for job_id, count in db.execute(select(sub.c.job_id, func.count()).group_by(sub.c.job_id)):
            result.setdefault(job_id, {})[key] = count
    return result


# --- Time to submit -------------------------------------------------------------------------


def _week(column: Any) -> Any:
    return cast(func.date_trunc("week", func.timezone("UTC", column)), Date)


def time_to_submit(db: Session, f: Filters) -> schemas.TimeToSubmitOut:
    seconds = Submission.time_to_submit_seconds
    where = (
        *f.job_conditions(),
        Submission.applied_at >= f.start,
        Submission.applied_at < f.end,
        seconds.is_not(None),
    )
    median = func.percentile_cont(0.5).within_group(seconds)
    count, mid, mean, fastest, slowest, quick = db.execute(
        select(
            func.count(),
            median,
            func.avg(seconds),
            func.min(seconds),
            func.max(seconds),
            func.count().filter(seconds <= QUICK_SECONDS),
        )
        .select_from(Submission)
        .join(JobOrder, JobOrder.id == Submission.job_id)
        .where(*where)
    ).one()
    week = _week(Submission.applied_at)
    weekly = {
        monday: (n, med)
        for monday, n, med in db.execute(
            select(week, func.count(), median)
            .select_from(Submission)
            .join(JobOrder, JobOrder.id == Submission.job_id)
            .where(*where)
            .group_by(week)
        )
    }
    return schemas.TimeToSubmitOut(
        count=count,
        median_seconds=float(mid) if mid is not None else None,
        average_seconds=round(float(mean), 1) if mean is not None else None,
        fastest_seconds=fastest,
        slowest_seconds=slowest,
        within_30_minutes=quick,
        weekly=[
            schemas.WeekPointOut(
                week=monday,
                submittals=weekly.get(monday, (0, None))[0],
                median_seconds=weekly.get(monday, (0, None))[1],
            )
            for monday in f.weeks
        ],
    )


# --- Submittals per recruiter per week ------------------------------------------------------


def submittals_by_recruiter(db: Session, f: Filters) -> schemas.SubmittalsByRecruiterOut:
    weeks = f.weeks
    week = _week(Submission.applied_at)
    credited = func.coalesce(JobOrder.owner_user_id, Submission.created_by_user_id)
    counts: dict[uuid.UUID | None, dict[date, int]] = {}
    for owner_id, monday, count in db.execute(
        select(credited, week, func.count())
        .select_from(Submission)
        .join(JobOrder, JobOrder.id == Submission.job_id)
        .where(*f.job_conditions(), Submission.applied_at >= f.start, Submission.applied_at < f.end)
        .group_by(credited, week)
    ):
        counts.setdefault(owner_id, {})[monday] = count
    # Everyone who can work a job is listed, so an idle recruiter shows as a row of zeros.
    people = select(User.id, User.name).where(
        User.id.in_([key for key in counts if key is not None])
        | (User.is_active.is_(True) & User.role.in_(RECRUITING_ROLES))
    )
    if f.recruiter_id is not None:
        people = people.where(User.id == f.recruiter_id)
    rows = [
        schemas.RecruiterWeeksOut(
            id=user_id,
            name=name,
            weeks=[counts.get(user_id, {}).get(monday, 0) for monday in weeks],
            total=sum(counts.get(user_id, {}).values()),
        )
        for user_id, name in db.execute(people)
    ]
    if None in counts:
        rows.append(
            schemas.RecruiterWeeksOut(
                id=None,
                name="Unassigned",
                weeks=[counts[None].get(monday, 0) for monday in weeks],
                total=sum(counts[None].values()),
            )
        )
    rows.sort(key=lambda row: (-row.total, row.name))
    return schemas.SubmittalsByRecruiterOut(weeks=weeks, rows=rows)


# --- Response rates -------------------------------------------------------------------------


def _sent_groups(f: Filters, *extra: Any) -> Any:
    """The outreach sent in the range, one row per candidate, job and channel (and `extra`)
    with the time of the first send."""
    m = OutreachMessage
    return (
        select(m.candidate_id, m.job_id, m.channel, *extra, func.min(m.sent_at).label("first_sent"))
        .join(JobOrder, JobOrder.id == m.job_id)
        .where(
            *f.job_conditions(),
            m.direction == Direction.OUTBOUND,
            m.kind == MessageKind.OUTREACH,
            m.status.in_(_SENT),
            m.candidate_id.is_not(None),
            m.sent_at >= f.start,
            m.sent_at < f.end,
        )
        .group_by(m.candidate_id, m.job_id, m.channel, *extra)
        .subquery()
    )


def _replied(sent: Any) -> Any:
    """SQL: the candidate wrote back about this job, on the same channel, after the first send.
    A reply that arrives after the range still counts: the rate is as of now."""
    reply = aliased(OutreachMessage)
    return exists().where(
        reply.direction == Direction.INBOUND,
        _is_reply(reply),
        reply.candidate_id == sent.c.candidate_id,
        reply.job_id == sent.c.job_id,
        reply.channel == sent.c.channel,
        reply.created_at >= sent.c.first_sent,
    )


def response_by_channel(db: Session, f: Filters) -> list[schemas.RateRowOut]:
    sent = _sent_groups(f)
    found = {
        channel: (contacted, replied)
        for channel, contacted, replied in db.execute(
            select(sent.c.channel, func.count(), func.sum(case((_replied(sent), 1), else_=0)))
            .select_from(sent)
            .group_by(sent.c.channel)
        )
    }
    rows = []
    for channel in ("sms", "email"):
        contacted, replied = found.get(channel, (0, 0))
        replied = int(replied)
        rows.append(
            schemas.RateRowOut(
                key=channel,
                label="Text message" if channel == "sms" else "Email",
                channel=channel,
                contacted=contacted,
                replied=replied,
                rate=_ratio(replied, contacted),
            )
        )
    return rows


def response_by_template(db: Session, f: Filters) -> list[schemas.RateRowOut]:
    sent = _sent_groups(f, OutreachMessage.template_id)
    rows = [
        schemas.RateRowOut(
            key=str(template_id) if template_id else "none",
            label=name or "No template",
            channel=channel,
            contacted=contacted,
            replied=int(replied),
            rate=_ratio(int(replied), contacted),
        )
        for template_id, name, channel, contacted, replied in db.execute(
            select(
                sent.c.template_id,
                MessageTemplate.name,
                sent.c.channel,
                func.count(),
                func.sum(case((_replied(sent), 1), else_=0)),
            )
            .select_from(sent)
            .outerjoin(MessageTemplate, MessageTemplate.id == sent.c.template_id)
            .group_by(sent.c.template_id, MessageTemplate.name, sent.c.channel)
        )
    ]
    rows.sort(key=lambda row: (-row.contacted, row.label))
    return rows


# --- Jobs with no submittal -----------------------------------------------------------------


def jobs_without_submittal(
    db: Session, f: Filters, *, now: datetime, limit: int | None = ALERT_LIMIT
) -> schemas.UnsubmittedJobsOut:
    """Open job orders received more than 24 hours ago with no submittal sent. A current list:
    the date range doesn't apply, so a job nobody has touched for weeks stays on it."""
    where = (
        *f.job_conditions(),
        JobOrder.status.in_(OPEN_JOBS),
        JobOrder.received_at <= now - UNSUBMITTED_AFTER,
        ~exists().where(Submission.job_id == JobOrder.id, Submission.applied_at.is_not(None)),
    )
    total = db.scalar(select(func.count()).select_from(JobOrder).where(*where)) or 0
    pending = (
        select(func.count())
        .where(
            Submission.job_id == JobOrder.id, Submission.status == SubmissionStatus.PENDING_APPROVAL
        )
        .scalar_subquery()
    )
    rows = db.execute(
        select(
            JobOrder.id,
            JobOrder.title,
            Client.name,
            JobOrder.owner_user_id,
            User.name,
            JobOrder.status,
            JobOrder.received_at,
            pending,
        )
        .outerjoin(Client, Client.id == JobOrder.client_id)
        .outerjoin(User, User.id == JobOrder.owner_user_id)
        .where(*where)
        .order_by(JobOrder.received_at, JobOrder.id)
        .limit(limit)
    )
    return schemas.UnsubmittedJobsOut(
        total=total,
        items=[
            schemas.UnsubmittedJobOut(
                id=job_id,
                title=title,
                client=client,
                owner_id=owner_id,
                owner=owner,
                status=JobStatus(status).value,
                received_at=received,
                hours_open=int((now - received).total_seconds() // 3600),
                pending_submittals=waiting,
            )
            for job_id, title, client, owner_id, owner, status, received, waiting in rows
        ],
    )


# --- Work done (the activity log) -----------------------------------------------------------


def work_done(db: Session, f: Filters) -> list[schemas.WorkDoneRowOut]:
    """What each person did in the range, from the actions they logged on client job orders.
    Here the recruiter filter is the actor, not the job's owner."""
    group_of = {action: group for group, actions in WORK_ACTIONS.items() for action in actions}
    job_ids = select(cast(JobOrder.id, String)).where(*f.job_conditions(owner=False))
    stmt = (
        select(Activity.actor_user_id, User.name, Activity.action, func.count())
        .join(User, User.id == Activity.actor_user_id)
        .where(
            Activity.actor_type == ActorType.USER,
            Activity.action.in_(group_of),
            Activity.occurred_at >= f.start,
            Activity.occurred_at < f.end,
            Activity.meta["job_id"].astext.in_(job_ids),
        )
        .group_by(Activity.actor_user_id, User.name, Activity.action)
    )
    if f.recruiter_id is not None:
        stmt = stmt.where(Activity.actor_user_id == f.recruiter_id)
    people: dict[uuid.UUID, dict[str, Any]] = {}
    for user_id, name, action, count in db.execute(stmt):
        row = people.setdefault(user_id, {"name": name, **dict.fromkeys(WORK_ACTIONS, 0)})
        row[group_of[action]] += count
    rows = [
        schemas.WorkDoneRowOut(
            user_id=user_id,
            name=row["name"],
            **{group: row[group] for group in WORK_ACTIONS},
            total=sum(row[group] for group in WORK_ACTIONS),
        )
        for user_id, row in people.items()
    ]
    rows.sort(key=lambda row: (-row.total, row.name))
    return rows
