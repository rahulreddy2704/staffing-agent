"""Placements: when a placed submission starts. Recorded with the status change to `placed`
(submissions.service.change_status) or afterwards from the placement form. No HTTP here."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import RateUnit
from app.modules.nudges.models import Placement, PlacementStatus
from app.modules.nudges.schemas import PlacementIn
from app.modules.submissions.models import Submission, SubmissionStatus


def get(db: Session, submission_id: uuid.UUID) -> Placement | None:
    return db.scalar(select(Placement).where(Placement.submission_id == submission_id))


def record(
    db: Session,
    submission: Submission,
    data: PlacementIn,
    *,
    actor: Actor,
    user_id: uuid.UUID | None,
) -> Placement:
    """Add or change the submission's placement. The caller commits."""
    if submission.status != SubmissionStatus.PLACED:
        raise DomainError("Only a placed submission has a start date.")
    if data.end_date is not None and data.end_date < data.start_date:
        raise DomainError("The end date can't be before the start date.")
    has_rate = data.bill_rate is not None or data.pay_rate is not None
    unit = (data.rate_unit or RateUnit.HOUR) if has_rate else None
    row = get(db, submission.id)
    created = row is None
    if row is None:
        row = Placement(id=uuid.uuid4(), submission_id=submission.id, created_by_user_id=user_id)
        db.add(row)
    # Placing again after a cancellation puts it back on; otherwise the status stays.
    previous = row.status if row.status not in (None, PlacementStatus.CANCELLED) else None
    values = {
        "start_date": data.start_date,
        "end_date": data.end_date,
        "bill_rate": data.bill_rate,
        "pay_rate": data.pay_rate,
        "rate_unit": unit,
        "status": PlacementStatus(data.status or previous or PlacementStatus.SCHEDULED),
    }
    changed = [name for name, value in values.items() if getattr(row, name, None) != value]
    for name in changed:
        setattr(row, name, values[name])
    if created or changed:
        db.flush()
        log_activity(
            db,
            actor=actor,
            action="placement.recorded" if created else "placement.updated",
            entity_type="placement",
            entity_id=row.id,
            metadata={
                "submission_id": submission.id,
                "candidate_id": submission.candidate_id,
                "job_id": submission.job_id,
                "start_date": data.start_date,
                "fields": None if created else sorted(changed),
            },
        )
    return row
