"""What happens to sequences and tasks outside the beat: a candidate's reply ends their
sequences (called from the outreach inbound path), and recruiters dismiss, snooze or finish
follow-up tasks. No HTTP here."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, PermissionDeniedError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder, JobStatus
from app.modules.nudges.models import (
    REPLY_STOPS,
    FollowUp,
    FollowUpKind,
    FollowUpStatus,
    NudgeRule,
    NudgeStep,
    StepStatus,
)
from app.modules.nudges.schemas import (
    FiredOut,
    FollowUpOut,
    FollowUpsOut,
    JobRef,
    PersonRef,
)
from app.modules.outreach.models import MessageStatus, OutreachMessage
from app.modules.submissions import board
from app.modules.submissions import service as submissions
from app.modules.submissions.models import Submission, SubmissionStatus

OPEN_JOB = (JobStatus.ACTIVE, JobStatus.ON_HOLD)
FIRED_WINDOW = timedelta(hours=24)
LIST_LIMIT = 200


def _now() -> datetime:
    return datetime.now(UTC)


# --- A candidate replied --------------------------------------------------------------------


def _cancel_log(db: Session, step: NudgeStep, trigger: str, reason: str) -> None:
    log_activity(
        db,
        actor=Actor.system(),
        action="nudge.cancelled",
        entity_type="nudge_step",
        entity_id=step.id,
        metadata={
            "trigger": trigger,
            "step": step.step,
            "reason": reason,
            "candidate_id": step.candidate_id,
            "job_id": step.job_id,
            "message_id": step.message_id,
        },
    )


def recall(
    db: Session, step: NudgeStep, message: OutreachMessage, trigger: str, reason: str
) -> None:
    """Call back a nudge that hasn't gone out yet: the message fails, the step is cancelled."""
    why = "the candidate replied" if reason == "replied" else reason.replace("_", " ")
    message.status, message.error = MessageStatus.FAILED, f"Cancelled: {why}."
    step.status, step.reason = StepStatus.CANCELLED, reason
    _cancel_log(db, step, trigger, reason)


def waiting_message(db: Session, step: NudgeStep) -> OutreachMessage | None:
    """The step's message, locked, if it is still waiting to go out."""
    if step.message_id is None:
        return None
    return db.scalar(
        select(OutreachMessage)
        .where(
            OutreachMessage.id == step.message_id,
            OutreachMessage.status.in_((MessageStatus.SCHEDULED, MessageStatus.QUEUED)),
        )
        .with_for_update()
    )


def candidate_replied(db: Session, candidate_id: uuid.UUID, now: datetime | None = None) -> None:
    """The candidate wrote to us: end their no-reply, pre-screen and confirm sequences, call
    back a nudge still waiting for quiet hours to end, and close a ghosting flag. In the
    reply's transaction, and safe to run for every reply: a sequence that already ended
    (cancelled, or out of steps) is left alone."""
    now = now or _now()
    stoppable = {
        r.id: r for r in db.scalars(select(NudgeRule).where(NudgeRule.trigger.in_(REPLY_STOPS)))
    }
    if not stoppable:
        return
    steps = list(
        db.scalars(
            select(NudgeStep)
            .where(NudgeStep.candidate_id == candidate_id, NudgeStep.rule_id.in_(stoppable))
            .order_by(NudgeStep.step)
        )
    )
    for step in steps:
        waiting = waiting_message(db, step) if step.status is StepStatus.FIRED else None
        if waiting is not None:
            recall(db, step, waiting, stoppable[step.rule_id].trigger, "replied")
    last: dict[tuple[uuid.UUID, uuid.UUID], NudgeStep] = {}
    for step in steps:  # the highest step of each sequence, whatever became of it
        last[(step.rule_id, step.subject_id)] = step
    for (rule_id, subject_id), step in last.items():
        rule = stoppable[rule_id]
        if step.status is StepStatus.CANCELLED or step.step >= rule.max_repeats:
            continue
        stop = NudgeStep(
            id=uuid.uuid4(),
            rule_id=rule_id,
            subject_id=subject_id,
            step=step.step + 1,
            candidate_id=candidate_id,
            job_id=step.job_id,
            status=StepStatus.CANCELLED,
            reason="replied",
            due_at=now,
            fired_at=now,
        )
        db.add(stop)
        db.flush()
        _cancel_log(db, stop, rule.trigger, "replied")
    flags = db.scalars(
        select(FollowUp).where(
            FollowUp.candidate_id == candidate_id,
            FollowUp.kind == FollowUpKind.GHOSTING_RISK,
            FollowUp.status == FollowUpStatus.OPEN,
        )
    )
    for flag in flags:
        close(db, flag, FollowUpStatus.DONE, "replied", Actor.system(), None, now)


# --- Tasks ----------------------------------------------------------------------------------


def close(
    db: Session,
    task: FollowUp,
    status: FollowUpStatus,
    resolution: str,
    actor: Actor,
    user_id: uuid.UUID | None,
    now: datetime,
) -> None:
    task.status, task.resolution, task.resolved_at = status, resolution, now
    task.resolved_by_user_id, task.snoozed_until = user_id, None
    log_activity(
        db,
        actor=actor,
        action=f"follow_up.{status.value}",
        entity_type="follow_up",
        entity_id=task.id,
        metadata={
            "kind": task.kind,
            "resolution": resolution,
            "candidate_id": task.candidate_id,
            "job_id": task.job_id,
        },
    )


def close_stale(db: Session, now: datetime) -> None:
    """Close open tasks that no longer apply: the job closed, or the client answered."""
    rows = db.execute(
        select(FollowUp, JobOrder.status, Submission.status, Submission.followed_up_at)
        .outerjoin(JobOrder, JobOrder.id == FollowUp.job_id)
        .outerjoin(Submission, Submission.id == FollowUp.submission_id)
        .where(FollowUp.status == FollowUpStatus.OPEN)
        .limit(LIST_LIMIT * 5)
    ).all()
    for task, job_status, submission_status, followed_up_at in rows:
        why = None
        if job_status is not None and job_status not in OPEN_JOB:
            why = "job_closed"
        elif task.kind is FollowUpKind.CLIENT_FOLLOWUP:
            if submission_status != SubmissionStatus.APPLIED:
                why = "status_changed"
            elif followed_up_at is not None and followed_up_at > task.created_at:
                why = "followed_up"  # the board's "Followed up" button counts
        if why:
            close(db, task, FollowUpStatus.DONE, why, Actor.system(), None, now)


def _mine(tenant: TenantContext, scope: str):  # noqa: ANN202
    if scope == "all" and tenant.is_admin:
        return FollowUp.id.is_not(None)
    return or_(FollowUp.assigned_user_id.is_(None), FollowUp.assigned_user_id == tenant.user_id)


def _task(tenant: TenantContext, task_id: uuid.UUID) -> FollowUp:
    task = tenant.db.scalar(select(FollowUp).where(FollowUp.id == task_id).with_for_update())
    if task is None or task.status is not FollowUpStatus.OPEN:
        raise NotFoundError("Follow-up not found.")
    mine = task.assigned_user_id in (None, tenant.user_id)
    if not (mine or tenant.is_admin):
        raise PermissionDeniedError("This follow-up belongs to another recruiter.")
    return task


def list_follow_ups(tenant: TenantContext, scope: str = "mine") -> FollowUpsOut:
    db, now = tenant.db, _now()
    rows = db.execute(
        select(FollowUp, Candidate.full_name, JobOrder.title)
        .join(Candidate, Candidate.id == FollowUp.candidate_id)
        .outerjoin(JobOrder, JobOrder.id == FollowUp.job_id)
        .where(FollowUp.status == FollowUpStatus.OPEN, _mine(tenant, scope))
        .order_by(FollowUp.due_at, FollowUp.id)
        .limit(LIST_LIMIT)
    ).all()
    tasks = [
        FollowUpOut(
            id=t.id,
            kind=t.kind,
            status=t.status,
            candidate=PersonRef(id=t.candidate_id, full_name=name),
            job=JobRef(id=t.job_id, title=title) if t.job_id else None,
            submission_id=t.submission_id,
            assigned_user_id=t.assigned_user_id,
            reason=t.reason,
            due_at=t.due_at,
            # Only while it still hides the task from the count.
            snoozed_until=t.snoozed_until if t.snoozed_until and t.snoozed_until > now else None,
        )
        for t, name, title in rows
    ]
    fired = db.execute(
        select(
            NudgeStep,
            NudgeRule.trigger,
            Candidate.full_name,
            JobOrder.title,
            OutreachMessage.status,
        )
        .join(NudgeRule, NudgeRule.id == NudgeStep.rule_id)
        .join(Candidate, Candidate.id == NudgeStep.candidate_id)
        .outerjoin(JobOrder, JobOrder.id == NudgeStep.job_id)
        .outerjoin(OutreachMessage, OutreachMessage.id == NudgeStep.message_id)
        .where(NudgeStep.fired_at > now - FIRED_WINDOW)
        .order_by(NudgeStep.fired_at.desc())
        .limit(LIST_LIMIT)
    ).all()
    return FollowUpsOut(
        tasks=tasks,
        fired_today=[
            FiredOut(
                id=step.id,
                trigger=trigger,
                status=step.status,
                reason=step.reason,
                candidate=PersonRef(id=step.candidate_id, full_name=name),
                job=JobRef(id=step.job_id, title=title) if step.job_id else None,
                fired_at=step.fired_at,
                message_id=step.message_id,
                message_status=status.value if status else None,
            )
            for step, trigger, name, title, status in fired
        ],
        count=count(tenant),
    )


def count(tenant: TenantContext) -> int:
    now = _now()
    return (
        tenant.db.scalar(
            select(func.count())
            .select_from(FollowUp)
            .where(
                FollowUp.status == FollowUpStatus.OPEN,
                or_(FollowUp.snoozed_until.is_(None), FollowUp.snoozed_until <= now),
                _mine(tenant, "mine"),
            )
        )
        or 0
    )


def dismiss(tenant: TenantContext, task_id: uuid.UUID) -> None:
    task = _task(tenant, task_id)
    close(
        tenant.db, task, FollowUpStatus.DISMISSED, "dismissed", tenant.actor, tenant.user_id, _now()
    )
    tenant.db.commit()


def snooze(tenant: TenantContext, task_id: uuid.UUID, hours: int) -> None:
    task = _task(tenant, task_id)
    now = _now()
    task.snoozed_until = now + timedelta(hours=hours)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="follow_up.snoozed",
        entity_type="follow_up",
        entity_id=task.id,
        metadata={
            "until": task.snoozed_until,
            "candidate_id": task.candidate_id,
            "job_id": task.job_id,
        },
    )
    tenant.db.commit()


def done(tenant: TenantContext, task_id: uuid.UUID, note: str | None) -> None:
    """The recruiter did it. For a client reminder that restarts BS6's follow-up clock on the
    submission, as the board's "Followed up" button does, so the next reminder counts from now."""
    db = tenant.db
    task = _task(tenant, task_id)
    if task.kind is FollowUpKind.CLIENT_FOLLOWUP and task.submission_id:
        submission = submissions._locked(db, task.submission_id)
        if submission.status == SubmissionStatus.APPLIED:
            board.mark_followed_up(db, tenant.actor, submission, note)
    close(db, task, FollowUpStatus.DONE, "done", tenant.actor, tenant.user_id, _now())
    db.commit()
