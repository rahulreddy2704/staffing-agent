"""How nudges show up elsewhere: in a candidate's or a job's activity timeline, and as a label
on the message in the conversation thread. Reads only, and no import of the engine, so the
candidates, jobs and outreach modules can use it."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.nudges.models import (
    FollowUp,
    FollowUpKind,
    FollowUpStatus,
    NudgeRule,
    NudgeStep,
    Placement,
)
from app.modules.submissions.models import Submission


def _entities(
    db: Session, *, candidate_id: uuid.UUID | None = None, job_id: uuid.UUID | None = None
) -> list[tuple[str, uuid.UUID]]:
    found: list[tuple[str, uuid.UUID]] = []
    steps = select(NudgeStep.id)
    tasks = select(FollowUp.id)
    placements = select(Placement.id).join(Submission, Submission.id == Placement.submission_id)
    if candidate_id is not None:
        steps = steps.where(NudgeStep.candidate_id == candidate_id)
        tasks = tasks.where(FollowUp.candidate_id == candidate_id)
        placements = placements.where(Submission.candidate_id == candidate_id)
    if job_id is not None:
        steps = steps.where(NudgeStep.job_id == job_id)
        tasks = tasks.where(FollowUp.job_id == job_id)
        placements = placements.where(Submission.job_id == job_id)
    found += [("nudge_step", i) for i in db.scalars(steps)]
    found += [("follow_up", i) for i in db.scalars(tasks)]
    found += [("placement", i) for i in db.scalars(placements)]
    return found


def candidate_entities(db: Session, candidate_id: uuid.UUID) -> list[tuple[str, uuid.UUID]]:
    """The candidate's nudge steps, follow-up tasks and placements, for their timeline."""
    return _entities(db, candidate_id=candidate_id)


def job_entities(db: Session, job_id: uuid.UUID) -> list[tuple[str, uuid.UUID]]:
    return _entities(db, job_id=job_id)


def labels(db: Session, message_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """message id -> the rule's trigger, for the messages that are nudges."""
    if not message_ids:
        return {}
    rows = db.execute(
        select(NudgeStep.message_id, NudgeRule.trigger)
        .join(NudgeRule, NudgeRule.id == NudgeStep.rule_id)
        .where(NudgeStep.message_id.in_(message_ids))
    )
    return {message_id: trigger.value for message_id, trigger in rows}


def ghosting_reasons(db: Session, job_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """candidate id -> why they're flagged as a ghosting risk for this job (open flags only)."""
    rows = db.execute(
        select(FollowUp.candidate_id, FollowUp.reason).where(
            FollowUp.job_id == job_id,
            FollowUp.kind == FollowUpKind.GHOSTING_RISK,
            FollowUp.status == FollowUpStatus.OPEN,
        )
    )
    return {candidate_id: reason for candidate_id, reason in rows}
