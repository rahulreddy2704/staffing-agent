"""The recruiter's "needs scheduling" list: submissions with no interview booked. Read-only;
the rules for each state live in offers.py and lifecycle.py."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.tenancy import TenantContext
from app.modules.jobs.models import JobOrder
from app.modules.scheduling import clock, lifecycle
from app.modules.scheduling.models import Interview, InterviewOffer, InterviewStatus, OfferStatus
from app.modules.scheduling.schemas import NeedsReason, NeedsSchedulingOut
from app.modules.scheduling.views import _Lookup, offer_out
from app.modules.submissions.models import Submission, SubmissionStatus

# --- needs scheduling ---------------------------------------------------------------------------


def _reason(offer: InterviewOffer, now: datetime) -> NeedsReason:
    if offer.other_times_requested_at is not None:
        return "other_times_requested"
    if offer.expires_at <= now:
        return "offer_expired"
    if offer.link_message_id is None:
        return "link_not_sent"
    return "awaiting_candidate"


def _needs_rows(
    db: Session,
    *,
    recruiter_id: uuid.UUID | None,
    job_id: uuid.UUID | None,
    candidate_id: uuid.UUID | None,
) -> list[tuple[Submission, InterviewOffer | None, NeedsReason, datetime]]:
    """Submissions in line for an interview with nothing booked: an open offer waiting on the
    candidate (or expired, or asked for other times), or a client who asked for an interview
    that nobody offered times for."""
    now = clock.now()
    booked = select(Interview.submission_id).where(
        Interview.status.in_((InterviewStatus.SCHEDULED, InterviewStatus.COMPLETED))
    )
    result: list[tuple[Submission, InterviewOffer | None, NeedsReason, datetime]] = []
    open_stmt = (
        select(InterviewOffer, Submission)
        .join(Submission, Submission.id == InterviewOffer.submission_id)
        .where(
            InterviewOffer.status == OfferStatus.OPEN,
            Submission.id.not_in(booked),
            Submission.status.in_(lifecycle.LIVE),
        )
    )
    if recruiter_id:
        open_stmt = open_stmt.where(InterviewOffer.created_by_user_id == recruiter_id)
    if job_id:
        open_stmt = open_stmt.where(InterviewOffer.job_id == job_id)
    if candidate_id:
        open_stmt = open_stmt.where(InterviewOffer.candidate_id == candidate_id)
    with_offer = set()
    for offer, submission in db.execute(open_stmt):
        with_offer.add(submission.id)
        result.append((submission, offer, _reason(offer, now), offer.created_at))
    wanted = (
        select(Submission)
        .join(JobOrder, JobOrder.id == Submission.job_id)
        .where(
            Submission.status == SubmissionStatus.INTERVIEW,
            Submission.id.not_in(booked),
            Submission.id.not_in(
                select(InterviewOffer.submission_id).where(
                    InterviewOffer.status == OfferStatus.OPEN
                )
            ),
        )
    )
    if recruiter_id:
        wanted = wanted.where(JobOrder.owner_user_id == recruiter_id)
    if job_id:
        wanted = wanted.where(Submission.job_id == job_id)
    if candidate_id:
        wanted = wanted.where(Submission.candidate_id == candidate_id)
    for submission in db.scalars(wanted):
        if submission.id not in with_offer:
            result.append((submission, None, "no_times", submission.status_changed_at))
    result.sort(key=lambda row: (row[3], row[0].id))
    return result


def needs_scheduling(
    tenant: TenantContext,
    *,
    recruiter_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    candidate_id: uuid.UUID | None = None,
) -> list[NeedsSchedulingOut]:
    db = tenant.db
    rows = _needs_rows(db, recruiter_id=recruiter_id, job_id=job_id, candidate_id=candidate_id)
    lookup = _Lookup(db, [r[0] for r in rows] + [r[1] for r in rows if r[1] is not None])
    return [
        NeedsSchedulingOut(
            submission_id=submission.id,
            candidate=lookup.candidate(submission.candidate_id),
            job=lookup.job(submission.job_id),
            client=lookup.client(submission.job_id),
            reason=reason,
            since=since,
            offer=offer_out(db, offer, lookup) if offer else None,
        )
        for submission, offer, reason, since in rows
    ]
