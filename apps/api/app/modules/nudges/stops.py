"""Why a sequence should stop (a reply, a closed job, a candidate who moved on), and calling back
a nudge that is held for quiet hours when one of these turns true while it waits."""

import uuid
from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.modules.jobs.models import JobOrder
from app.modules.matching.models import Match, MatchStatus
from app.modules.nudges import actions
from app.modules.nudges.discovery import BATCH, Subject
from app.modules.nudges.models import (
    STARTS,
    NudgeRule,
    NudgeStep,
    Placement,
    PlacementStatus,
    StepStatus,
    Trigger,
)
from app.modules.outreach.models import MessageStatus, OutreachMessage, OutreachThread
from app.modules.prescreen.models import Prescreen, PrescreenStatus
from app.modules.submissions.models import Submission, SubmissionStatus

NO_REPLY = (Trigger.OUTREACH_NO_REPLY, Trigger.PRESCREEN_PENDING)


def last_inbound(db: Session, candidate_id: uuid.UUID) -> datetime | None:
    return db.scalar(
        select(func.max(OutreachThread.last_inbound_at)).where(
            OutreachThread.candidate_id == candidate_id
        )
    )


def stop_reason(db: Session, rule: NudgeRule, s: Subject, done: list[NudgeStep]) -> str | None:
    """Why the next step must not go out, or None. A reply counts from the last step (or from
    the message that went unanswered)."""
    floor = done[-1].fired_at if done else s.reply_floor
    heard = last_inbound(db, s.candidate_id)
    if floor is not None and heard is not None and heard > floor:
        return "replied"
    if rule.trigger not in NO_REPLY:
        return None
    job = db.get(JobOrder, s.job_id) if s.job_id else None
    if job is None or job.status not in actions.OPEN_JOB:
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


def held_reason(db: Session, rule: NudgeRule, step: NudgeStep) -> str | None:
    """Why a nudge still waiting for quiet hours to end should be called back, or None."""
    if rule.trigger in STARTS:
        placement = db.get(Placement, step.subject_id)
        submission = db.get(Submission, placement.submission_id) if placement else None
        on = placement is not None and placement.status in (
            PlacementStatus.SCHEDULED,
            PlacementStatus.ACTIVE,
        )
        if not on or submission is None or submission.status != SubmissionStatus.PLACED:
            return "placement_ended"
        return None
    if rule.trigger is Trigger.PRESCREEN_PENDING:
        screen = db.get(Prescreen, step.subject_id)
        if screen is None or screen.status is not PrescreenStatus.ACTIVE or screen.started_at:
            return "moved_on"
    subject = Subject(step.subject_id, step.candidate_id, step.job_id, step.due_at, None)
    return stop_reason(db, rule, subject, [step])


def recall_held(db: Session, rules: dict[uuid.UUID, NudgeRule]) -> int:
    """Each run: call back nudges held for quiet hours whose reason to send has gone."""
    held = db.scalars(
        select(NudgeStep)
        .join(
            OutreachMessage,
            and_(
                OutreachMessage.id == NudgeStep.message_id,
                OutreachMessage.agency_id == NudgeStep.agency_id,
            ),
        )
        .where(
            NudgeStep.status == StepStatus.FIRED, OutreachMessage.status == MessageStatus.SCHEDULED
        )
        .order_by(NudgeStep.fired_at)
        .limit(BATCH)
    ).all()
    recalled = 0
    for step in held:
        rule = rules.get(step.rule_id)
        reason = held_reason(db, rule, step) if rule else None
        message = actions.waiting_message(db, step) if reason else None
        if rule is not None and reason and message is not None:
            actions.recall(db, step, message, rule.trigger, reason)
            recalled += 1
    return recalled
