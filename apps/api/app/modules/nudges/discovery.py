"""Finding what each rule is about: SQL only, one function per trigger. A subject is the thing a
rule counts from (an unanswered message, a pre-screen link, a placement, a submission) and the
moment its first step is due. Subjects whose sequence already ended are left out here."""

import math
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobKind, JobOrder
from app.modules.nudges.models import (
    NUDGED,
    NudgeRule,
    NudgeStep,
    Placement,
    PlacementStatus,
    StepStatus,
)
from app.modules.outreach import compliance
from app.modules.outreach.models import (
    Direction,
    MessageKind,
    MessageStatus,
    OutreachMessage,
    OutreachThread,
)
from app.modules.prescreen.models import Prescreen, PrescreenStatus
from app.modules.submissions import board
from app.modules.submissions.models import Submission, SubmissionStatus

# One run looks at this many subjects per rule; the rest wait for the next run (5 minutes).
BATCH = 200
# Start-day messages go out at this local hour (the candidate's time zone, from their state).
START_HOUR = 9
SENT = (MessageStatus.SENT, MessageStatus.DELIVERED)


@dataclass(slots=True)
class Subject:
    id: uuid.UUID
    candidate_id: uuid.UUID
    job_id: uuid.UUID | None
    # When step 1 is due.
    first_due: datetime
    # Who the message goes out under, and who a task is assigned to.
    user_id: uuid.UUID | None
    # A reply after this ends the sequence (the message that went unanswered).
    reply_floor: datetime | None = None
    # No step after this (the start has passed, or the check-in day is over).
    expires_at: datetime | None = None
    submission_id: uuid.UUID | None = None
    # Template values only this rule has: start_date, screening_link.
    values: dict[str, str] = field(default_factory=dict)


def replied_since(candidate_id: ColumnElement, moment: ColumnElement) -> ColumnElement[bool]:
    """SQL: the candidate wrote to us (any conversation) after `moment`."""
    return exists().where(
        OutreachThread.candidate_id == candidate_id, OutreachThread.last_inbound_at > moment
    )


def sequence_over(rule: NudgeRule, subject_id: ColumnElement) -> ColumnElement[bool]:
    """SQL: the rule already did all its steps for this subject, or was cancelled for it."""
    return exists().where(
        NudgeStep.rule_id == rule.id,
        NudgeStep.subject_id == subject_id,
        or_(NudgeStep.status == StepStatus.CANCELLED, NudgeStep.step >= rule.max_repeats),
    )


def _delay(rule: NudgeRule) -> timedelta:
    return timedelta(hours=rule.delay_hours)


def outreach_no_reply(db: Session, rule: NudgeRule, now: datetime) -> list[Subject]:
    """The latest message we started to a candidate about a job (not a nudge, not a pre-screen
    link) that nobody answered."""
    m, newer = OutreachMessage, aliased(OutreachMessage)
    stmt = (
        select(m)
        .where(
            m.direction == Direction.OUTBOUND,
            m.kind == MessageKind.OUTREACH,
            m.status.in_(SENT),
            m.sent_at.is_not(None),
            m.job_id.is_not(None),
            m.candidate_id.is_not(None),
            m.sent_at >= rule.active_since,
            m.sent_at <= now - _delay(rule),
            ~exists().where(NudgeStep.message_id == m.id),
            ~exists().where(Prescreen.link_message_id == m.id),
            ~exists().where(
                newer.candidate_id == m.candidate_id,
                newer.job_id == m.job_id,
                newer.direction == Direction.OUTBOUND,
                newer.status.in_(SENT),
                newer.sent_at > m.sent_at,
                ~exists().where(NudgeStep.message_id == newer.id),
            ),
            ~replied_since(m.candidate_id, m.sent_at),
            ~sequence_over(rule, m.id),
        )
        .order_by(m.sent_at)
        .limit(BATCH)
    )
    return [
        Subject(
            row.id,
            row.candidate_id,
            row.job_id,
            row.sent_at + _delay(rule),
            row.sent_by_user_id,
            reply_floor=row.sent_at,
        )
        for row in db.scalars(stmt)
    ]


def prescreen_pending(db: Session, rule: NudgeRule, now: datetime) -> list[Subject]:
    """A pre-screen link that went out and hasn't been opened."""
    from app.modules.prescreen.links import link_url  # prescreen sends through outreach

    p, m = Prescreen, OutreachMessage
    stmt = (
        select(p, m.sent_at, m.sent_by_user_id)
        .join(m, and_(m.id == p.link_message_id, m.agency_id == p.agency_id))
        .where(
            p.status == PrescreenStatus.ACTIVE,
            p.started_at.is_(None),
            p.expires_at > now,
            m.status.in_(SENT),
            m.sent_at >= rule.active_since,
            m.sent_at <= now - _delay(rule),
            ~replied_since(p.candidate_id, m.sent_at),
            ~sequence_over(rule, p.id),
        )
        .order_by(m.sent_at)
        .limit(BATCH)
    )
    return [
        Subject(
            screen.id,
            screen.candidate_id,
            screen.job_id,
            sent_at + _delay(rule),
            user_id,
            reply_floor=sent_at,
            expires_at=screen.expires_at,
            values={"screening_link": link_url(screen.token)},
        )
        for screen, sent_at, user_id in db.execute(stmt)
    ]


def start_at(start: date, candidate: Candidate) -> datetime:
    """START_HOUR on the start date in the candidate's time zone (UTC)."""
    zone = ZoneInfo(compliance.zones_for(candidate.state, candidate.phone)[0])
    return datetime.combine(start, time(START_HOUR), tzinfo=zone).astimezone(UTC)


def _placements(db: Session, rule: NudgeRule, now: datetime, ahead: int) -> list[tuple]:
    today = now.date()
    stmt = (
        select(Placement, Submission, Candidate, JobOrder.owner_user_id)
        .join(Submission, Submission.id == Placement.submission_id)
        .join(Candidate, Candidate.id == Submission.candidate_id)
        .join(JobOrder, JobOrder.id == Submission.job_id)
        .where(
            Placement.status.in_((PlacementStatus.SCHEDULED, PlacementStatus.ACTIVE)),
            Submission.status == SubmissionStatus.PLACED,
            Placement.start_date >= today - timedelta(days=2),
            Placement.start_date <= today + timedelta(days=ahead + 2),
            ~sequence_over(rule, Placement.id),
        )
        .order_by(Placement.start_date)
        .limit(BATCH)
    )
    return list(db.execute(stmt))


def _starting(
    rows: list[tuple],
    first_due: Callable[[datetime], datetime],
    expires: Callable[[datetime], datetime],
) -> list[Subject]:
    subjects = []
    for placement, submission, candidate, owner in rows:
        start = start_at(placement.start_date, candidate)
        subjects.append(
            Subject(
                placement.id,
                submission.candidate_id,
                submission.job_id,
                first_due(start),
                submission.applied_by_user_id or submission.created_by_user_id or owner,
                expires_at=expires(start),
                submission_id=submission.id,
                values={"start_date": f"{placement.start_date:%A, %b} {placement.start_date.day}"},
            )
        )
    return subjects


def start_confirm(db: Session, rule: NudgeRule, now: datetime) -> list[Subject]:
    rows = _placements(db, rule, now, math.ceil(rule.delay_hours / 24))
    return _starting(rows, lambda start: start - _delay(rule), lambda start: start)


def start_checkin(db: Session, rule: NudgeRule, now: datetime) -> list[Subject]:
    rows = _placements(db, rule, now, 0)
    return _starting(
        rows,
        lambda start: start + _delay(rule),
        lambda start: start + _delay(rule) + timedelta(days=1),
    )


def client_followup(db: Session, rule: NudgeRule, now: datetime) -> list[Subject]:
    """A client submittal that went out and has had no news (BS6's follow-up clock, with this
    rule's delay)."""
    stmt = (
        select(Submission)
        .join(JobOrder, JobOrder.id == Submission.job_id)
        .where(
            board.follow_up_due(now, _delay(rule)),
            JobOrder.kind == JobKind.CLIENT_JOB_ORDER,
            Submission.applied_at >= rule.active_since,
            ~sequence_over(rule, Submission.id),
        )
        .order_by(Submission.status_changed_at)
        .limit(BATCH)
    )
    return [
        Subject(
            s.id,
            s.candidate_id,
            s.job_id,
            max(s.status_changed_at, s.followed_up_at or s.status_changed_at) + _delay(rule),
            s.applied_by_user_id or s.created_by_user_id,
            submission_id=s.id,
        )
        for s in db.scalars(stmt)
    ]


def ghosting(db: Session, rule: NudgeRule, now: datetime) -> list[tuple]:
    """(subject id, candidate id, job id, nudges, first nudge, last nudge) for sequences that
    got `max_repeats` nudges with no answer, the last one `delay` ago. Others are skipped."""
    s, other = NudgeStep, aliased(NudgeStep)
    rules = select(NudgeRule.id).where(NudgeRule.trigger.in_(NUDGED))
    stmt = (
        select(
            s.subject_id,
            s.candidate_id,
            s.job_id,
            func.count(),
            func.min(s.fired_at),
            func.max(s.fired_at),
        )
        .where(s.rule_id.in_(rules), s.status == StepStatus.FIRED)
        .where(
            ~exists().where(
                other.subject_id == s.subject_id,
                or_(other.status == StepStatus.CANCELLED, other.rule_id == rule.id),
            )
        )
        .group_by(s.subject_id, s.candidate_id, s.job_id)
        .having(func.count() >= rule.max_repeats, func.max(s.fired_at) <= now - _delay(rule))
        .order_by(func.max(s.fired_at))
        .limit(BATCH)
    )
    return list(db.execute(stmt))
