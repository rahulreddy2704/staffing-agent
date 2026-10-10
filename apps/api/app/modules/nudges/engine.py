"""Evaluating the rules: the Celery beat task body (every 5 minutes). No HTTP here.

Each run, for every agency with Recruitment on and every enabled rule, it looks for subjects
whose next step is due and does it:

- Candidate messages (no reply, pre-screen pending, confirm the start, start-day check-in) are
  queued through outreach's own path (`sending.queue`), so consent, opt-outs, the daily and
  weekly limits and quiet hours apply: a nudge due at night is queued as `scheduled` and
  released by outreach's dispatcher, and a nudge blocked by an opt-out is never sent.
- Client follow-ups and ghosting flags create a task in the recruiter's follow-up list. Nothing
  goes to the client.

Every step is recorded in nudge_steps, unique per rule, subject and step, so running twice (or
two workers at once) does each step once. A step that is due but can't go out is recorded too
(skipped for now, or cancelled for good), with the reason. A sequence stops when the candidate
replies (also from the inbound path: actions.candidate_replied), the job closes or fills, the
candidate is rejected or submitted, or the candidate opts out.
"""

import logging
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.core.tenancy import cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder, JobStatus
from app.modules.matching.models import Match, MatchStatus
from app.modules.nudges import actions, discovery, rules
from app.modules.nudges.discovery import Subject
from app.modules.nudges.models import (
    NUDGED,
    FollowUp,
    FollowUpKind,
    FollowUpStatus,
    NudgeRule,
    NudgeStep,
    RuleChannel,
    StepStatus,
    Trigger,
)
from app.modules.outreach import compliance, sending
from app.modules.outreach.models import BlockReason, Channel, MessageKind, OutreachThread
from app.modules.submissions.models import Submission, SubmissionStatus

logger = logging.getLogger(__name__)

OPEN_JOB = (JobStatus.ACTIVE, JobStatus.ON_HOLD)
# The candidate can't be reached on any channel: the sequence is over, not just delayed.
FOR_GOOD = frozenset(
    {
        BlockReason.OPTED_OUT,
        BlockReason.NO_CONSENT,
        BlockReason.NO_ADDRESS,
        BlockReason.INVALID_ADDRESS,
        BlockReason.DO_NOT_USE,
    }
)
# If every channel is blocked, the reason that may pass (a limit, a missing setting) is shown.
HOPEFUL = (BlockReason.LIMIT_REACHED, BlockReason.NO_SMS_NUMBER, BlockReason.NO_POSTAL_ADDRESS)
CHANNELS = {
    RuleChannel.AUTO: (Channel.SMS, Channel.EMAIL),
    RuleChannel.SMS: (Channel.SMS,),
    RuleChannel.EMAIL: (Channel.EMAIL,),
}


def _now() -> datetime:
    return datetime.now(UTC)


def evaluate(now: datetime | None = None) -> dict[str, int]:
    """Every agency with Recruitment on. One agency failing doesn't stop the others."""
    total: Counter[str] = Counter()
    found = cross_tenant_lookup("lookup_nudge_agencies")
    for agency_id in found.agency_ids if found else []:
        try:
            total.update(run_agency(agency_id, now))
        except Exception:
            logger.exception("follow-up nudges for agency %s failed", agency_id)
    return dict(total)


def run_agency(agency_id: uuid.UUID, now: datetime | None = None) -> Counter[str]:
    now = now or _now()
    counts: Counter[str] = Counter()
    with tenant_session(agency_id) as db:
        agency = db.get(Agency, agency_id)
        if agency is None or not agency.recruitment_enabled:
            return counts
        for rule in rules.ensure(db, Actor.system(), now):
            if rule.enabled:
                counts.update(RUNNERS[rule.trigger](db, rule, now))
        actions.close_stale(db, now)
        db.commit()
    return counts


# --- Candidate messages ---------------------------------------------------------------------


def _duplicate(exc: Exception) -> bool:
    """The (rule, subject, step) key was taken first by another run."""
    if not isinstance(exc, IntegrityError):
        return False
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None) == "uq_nudge_steps_key"


def _steps_of(db: Session, rule: NudgeRule, ids: list[uuid.UUID]) -> dict[uuid.UUID, list]:
    found: dict[uuid.UUID, list[NudgeStep]] = {}
    if ids:
        rows = db.scalars(
            select(NudgeStep)
            .where(NudgeStep.rule_id == rule.id, NudgeStep.subject_id.in_(ids))
            .order_by(NudgeStep.step)
        )
        for row in rows:
            found.setdefault(row.subject_id, []).append(row)
    return found


def _record(
    db: Session,
    rule: NudgeRule,
    s: Subject,
    n: int,
    due: datetime,
    now: datetime,
    status: StepStatus,
    reason: str | None = None,
    message_id: uuid.UUID | None = None,
    detail: str | None = None,
) -> NudgeStep:
    """Add the step (a duplicate raises IntegrityError) and log it."""
    step = NudgeStep(
        id=uuid.uuid4(),
        rule_id=rule.id,
        subject_id=s.id,
        step=n,
        candidate_id=s.candidate_id,
        job_id=s.job_id,
        status=status,
        reason=reason,
        due_at=due,
        fired_at=now,
        message_id=message_id,
    )
    db.add(step)
    db.flush()
    log_activity(
        db,
        actor=Actor.system(),
        action=f"nudge.{status.value}",
        entity_type="nudge_step",
        entity_id=step.id,
        metadata={
            "trigger": rule.trigger,
            "step": n,
            "reason": reason,
            "detail": detail,
            "candidate_id": s.candidate_id,
            "job_id": s.job_id,
            "message_id": message_id,
        },
    )
    return step


def last_inbound(db: Session, candidate_id: uuid.UUID) -> datetime | None:
    return db.scalar(
        select(func.max(OutreachThread.last_inbound_at)).where(
            OutreachThread.candidate_id == candidate_id
        )
    )


def _stop_reason(db: Session, rule: NudgeRule, s: Subject, done: list[NudgeStep]) -> str | None:
    floor = done[-1].fired_at if done else s.reply_floor
    heard = last_inbound(db, s.candidate_id)
    if floor is not None and heard is not None and heard > floor:
        return "replied"
    if rule.trigger not in (Trigger.OUTREACH_NO_REPLY, Trigger.PRESCREEN_PENDING):
        return None
    job = db.get(JobOrder, s.job_id) if s.job_id else None
    if job is None or job.status not in OPEN_JOB:
        return "job_closed"
    match = db.scalar(
        select(Match).where(Match.job_id == s.job_id, Match.candidate_id == s.candidate_id)
    )
    if match is not None and match.status in (MatchStatus.REJECTED, MatchStatus.APPLIED):
        return "moved_on"
    live = db.scalar(
        select(Submission.id).where(
            Submission.job_id == s.job_id,
            Submission.candidate_id == s.candidate_id,
            Submission.status != SubmissionStatus.WITHDRAWN,
        )
    )
    return "moved_on" if live is not None else None


def pick_channel(
    db: Session, ctx: sending.Sender, preference: RuleChannel, candidate: Candidate, now: datetime
) -> tuple[Channel | None, compliance.Verdict]:
    verdicts = []
    for channel in CHANNELS[preference]:
        verdict = compliance.check(
            db,
            agency=ctx.agency,
            settings=ctx.settings,
            channel=channel,
            address=sending.address_of(candidate, channel),
            candidate=candidate,
            kind=MessageKind.OUTREACH,
            now=now,
        )
        if verdict.block is None:
            return channel, verdict
        verdicts.append(verdict)
    for wanted in HOPEFUL:
        for verdict in verdicts:
            if verdict.block is wanted:
                return None, verdict
    return None, verdicts[0]


def _message_step(
    db: Session,
    rule: NudgeRule,
    s: Subject,
    n: int,
    due: datetime,
    done: list[NudgeStep],
    now: datetime,
) -> str:
    def record(
        status: StepStatus,
        reason: str | None,
        message_id: uuid.UUID | None = None,
        detail: str | None = None,
    ) -> str:
        _record(db, rule, s, n, due, now, status, reason, message_id, detail)
        return status.value

    reason = _stop_reason(db, rule, s, done)
    if reason:
        return record(StepStatus.CANCELLED, reason)
    candidate = db.get(Candidate, s.candidate_id)
    job = db.get(JobOrder, s.job_id) if s.job_id else None
    assert candidate is not None
    ctx = sending.sender(db, rule.agency_id, s.user_id)
    channel, verdict = pick_channel(db, ctx, rule.channel, candidate, now)
    if channel is None:
        assert verdict.block is not None
        status = StepStatus.CANCELLED if verdict.block in FOR_GOOD else StepStatus.SKIPPED
        return record(status, verdict.block.value)
    try:
        subject = rule.subject if channel is Channel.EMAIL else None
        text = sending.TemplateText(subject, rule.body or "")
        rendered = sending.render(text, {**sending.values(ctx, job, candidate), **s.values})
    except DomainError as exc:
        return record(StepStatus.SKIPPED, "template_error", detail=exc.message)
    address = sending.address_of(candidate, channel)
    assert address is not None
    # The message first, then the step: a duplicate step rolls both back, so nothing is sent.
    # A start message isn't tied to the job: sending it would move the match back to
    # "contacted" (delivery.record_contact), and it isn't a reply to outreach about the job.
    message = sending.queue(
        db,
        ctx,
        channel=channel,
        address=address,
        candidate=candidate,
        job_id=s.job_id if rule.trigger in NUDGED else None,
        rendered=rendered,
        verdict=verdict,
        kind=MessageKind.OUTREACH,
        personalize=False,
        actor=Actor.system(),
    )
    db.flush()
    held = "held_for_quiet_hours" if verdict.send_after else None
    return record(StepStatus.FIRED, held, message.id)


def _run_messages(
    db: Session, rule: NudgeRule, subjects: list[Subject], now: datetime
) -> Counter[str]:
    counts: Counter[str] = Counter()
    steps = _steps_of(db, rule, [s.id for s in subjects])
    gap = timedelta(hours=rule.repeat_hours)
    for s in subjects:
        done = steps.get(s.id, [])
        n = (done[-1].step if done else 0) + 1
        due = s.first_due + (n - 1) * gap
        if done:
            due = max(due, done[-1].fired_at + gap)
        if now < due or (s.expires_at is not None and now >= s.expires_at):
            continue
        try:
            with db.begin_nested():
                outcome = _message_step(db, rule, s, n, due, done, now)
        except Exception as exc:
            if not _duplicate(exc):  # a duplicate: another run did this step first
                logger.exception("nudge %s for %s failed", rule.trigger, s.id)
            continue
        counts[outcome] += 1
        db.commit()
    return counts


def _outreach(db: Session, rule: NudgeRule, now: datetime) -> Counter[str]:
    return _run_messages(db, rule, discovery.outreach_no_reply(db, rule, now), now)


def _prescreen(db: Session, rule: NudgeRule, now: datetime) -> Counter[str]:
    return _run_messages(db, rule, discovery.prescreen_pending(db, rule, now), now)


def _confirm(db: Session, rule: NudgeRule, now: datetime) -> Counter[str]:
    return _run_messages(db, rule, discovery.start_confirm(db, rule, now), now)


def _checkin(db: Session, rule: NudgeRule, now: datetime) -> Counter[str]:
    return _run_messages(db, rule, discovery.start_checkin(db, rule, now), now)


# --- Tasks for the recruiter ----------------------------------------------------------------


def _task(
    db: Session,
    rule: NudgeRule,
    s: Subject,
    n: int,
    due: datetime,
    now: datetime,
    kind: FollowUpKind,
    reason: str,
    user_id: uuid.UUID | None,
) -> None:
    step = _record(db, rule, s, n, due, now, StepStatus.FIRED)
    task = FollowUp(
        id=uuid.uuid4(),
        kind=kind,
        step_id=step.id,
        candidate_id=s.candidate_id,
        job_id=s.job_id,
        submission_id=s.submission_id,
        assigned_user_id=user_id,
        reason=reason,
        due_at=now,
    )
    db.add(task)
    db.flush()
    log_activity(
        db,
        actor=Actor.system(),
        action="follow_up.created",
        entity_type="follow_up",
        entity_id=task.id,
        metadata={
            "kind": kind,
            "reason": reason,
            "candidate_id": s.candidate_id,
            "job_id": s.job_id,
        },
    )


def _span(hours: int) -> str:
    return f"{hours // 24} days" if hours % 24 == 0 and hours >= 48 else f"{hours} hours"


def _client(db: Session, rule: NudgeRule, now: datetime) -> Counter[str]:
    counts: Counter[str] = Counter()
    subjects = discovery.client_followup(db, rule, now)
    steps = _steps_of(db, rule, [s.id for s in subjects])
    gap = timedelta(hours=rule.repeat_hours)
    for s in subjects:
        done = steps.get(s.id, [])
        n = (done[-1].step if done else 0) + 1
        due = s.first_due
        if done:  # a reminder is waiting for its recruiter, or the gap since they closed it
            previous = db.scalar(select(FollowUp).where(FollowUp.step_id == done[-1].id))
            if previous is None or previous.status is FollowUpStatus.OPEN:
                continue
            due = max(due, (previous.resolved_at or now) + gap)
        if now < due:
            continue
        try:
            with db.begin_nested():
                job = db.get(JobOrder, s.job_id) if s.job_id else None
                if job is None or job.status not in OPEN_JOB:
                    _record(db, rule, s, n, due, now, StepStatus.CANCELLED, "job_closed")
                    outcome = "cancelled"
                else:
                    why = f"No news from the client in {_span(rule.delay_hours)}. Follow up."
                    _task(db, rule, s, n, due, now, FollowUpKind.CLIENT_FOLLOWUP, why, s.user_id)
                    outcome = "fired"
        except Exception as exc:
            if not _duplicate(exc):
                logger.exception("client follow-up %s failed", s.id)
            continue
        counts[outcome] += 1
        db.commit()
    return counts


def _ghosting(db: Session, rule: NudgeRule, now: datetime) -> Counter[str]:
    counts: Counter[str] = Counter()
    for subject_id, candidate_id, job_id, nudges, first, last in discovery.ghosting(db, rule, now):
        s = Subject(subject_id, candidate_id, job_id, last, None)
        try:
            with db.begin_nested():
                heard = last_inbound(db, candidate_id)
                job = db.get(JobOrder, job_id) if job_id else None
                flagged = db.scalar(
                    select(FollowUp.id).where(
                        FollowUp.candidate_id == candidate_id,
                        FollowUp.job_id == job_id,
                        FollowUp.kind == FollowUpKind.GHOSTING_RISK,
                        FollowUp.status == FollowUpStatus.OPEN,
                    )
                )
                skip = (
                    "replied"
                    if heard is not None and heard > first
                    else "job_closed"
                    if job is None or job.status not in OPEN_JOB
                    else "already_flagged"
                    if flagged is not None
                    else None
                )
                if skip:
                    _record(db, rule, s, 1, last, now, StepStatus.SKIPPED, skip)
                    outcome = "skipped"
                else:
                    owner = job.owner_user_id if job else None
                    days = max(1, (now - first).days)
                    why = f"No reply after {nudges} nudges over {days} days. May have gone quiet."
                    _task(db, rule, s, 1, last, now, FollowUpKind.GHOSTING_RISK, why, owner)
                    outcome = "fired"
        except Exception as exc:
            if not _duplicate(exc):
                logger.exception("ghosting check %s failed", subject_id)
            continue
        counts[outcome] += 1
        db.commit()
    return counts


RUNNERS = {
    Trigger.OUTREACH_NO_REPLY: _outreach,
    Trigger.PRESCREEN_PENDING: _prescreen,
    Trigger.START_CONFIRM: _confirm,
    Trigger.START_CHECKIN: _checkin,
    Trigger.CLIENT_FOLLOWUP: _client,
    Trigger.GHOSTING_RISK: _ghosting,
}
