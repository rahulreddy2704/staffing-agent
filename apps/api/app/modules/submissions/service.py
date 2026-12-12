"""Applying bench consultants to requirements, and each submission's status (BS5). No HTTP.

Apply prepares a "ready" submission: where to apply, which resume to send and a vendor email
draft. Nothing leaves the agency until the recruiter confirms it went out ("Applied? Yes", the
vendor email is sent, or the Chrome extension reports the recruiter submitted), which moves it
to "applied". Every path that sends checks rule 18 (duplicates.py) under a lock on the
candidate row. Every status change goes through set_status() and is logged with from/to.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError, DomainError, NotFoundError, PermissionDeniedError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency, User
from app.modules.candidates.models import BenchStatus, Candidate, CandidateStatus, RateUnit
from app.modules.jobs.models import JobKind, JobOrder, JobStatus
from app.modules.mailboxes.service import get_mailbox
from app.modules.matching import service as matching
from app.modules.nudges import placements
from app.modules.nudges.schemas import PlacementIn
from app.modules.submissions import prepared, requirement, stats, trust
from app.modules.submissions.duplicates import end_client_key, find_duplicate
from app.modules.submissions.emails import EmailDraft, Sender, vendor_email_draft
from app.modules.submissions.models import (
    UNSENT_STATUSES,
    AppliedVia,
    Submission,
    SubmissionEmail,
    SubmissionStatus,
)
from app.modules.submissions.requirement import ApplyTarget
from app.modules.submissions.schemas import ApplyIn
from app.modules.vendor_contacts import service as vendor_contacts

APPLYABLE_JOB_STATUSES = frozenset({JobStatus.ACTIVE})
# The main path. A move back along it is a correction: the later stages didn't happen.
_STAGES = {
    SubmissionStatus.APPLIED: 1,
    SubmissionStatus.VENDOR_ACK: 2,
    SubmissionStatus.INTERVIEW: 3,
    SubmissionStatus.PLACED: 4,
}
# The vendor moved it on: acknowledged, interviewed, rejected or placed.
RESPONDED = frozenset(
    {
        SubmissionStatus.VENDOR_ACK,
        SubmissionStatus.INTERVIEW,
        SubmissionStatus.REJECTED,
        SubmissionStatus.PLACED,
    }
)


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class ApplyResult:
    submission: Submission
    target: ApplyTarget
    resume: prepared.ResumeInfo | None
    email_draft: EmailDraft | None
    from_email: str | None
    readiness: prepared.Readiness | None


# --- Loading ------------------------------------------------------------------------------


def load_options() -> list:
    return [
        selectinload(Submission.candidate),
        selectinload(Submission.job),
        selectinload(Submission.applied_by),
    ]


def get(db: Session, submission_id: uuid.UUID) -> Submission:
    submission = db.scalar(
        select(Submission)
        .where(Submission.id == submission_id)
        .options(*load_options())
        .execution_options(populate_existing=True)
    )
    if submission is None:
        raise NotFoundError("Submission not found.")
    return submission


def _locked(db: Session, submission_id: uuid.UUID) -> Submission:
    submission = db.scalar(
        select(Submission)
        .where(Submission.id == submission_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if submission is None:
        raise NotFoundError("Submission not found.")
    return submission


def lock_candidate(db: Session, candidate_id: uuid.UUID) -> Candidate:
    """Serializes everything that can send this consultant (rule 18 is checked under it)."""
    candidate = db.scalar(
        select(Candidate)
        .where(Candidate.id == candidate_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if candidate is None:
        raise NotFoundError("Candidate not found.")
    return candidate


def latest_emails(db: Session, submission_ids: list[uuid.UUID]) -> dict[uuid.UUID, SubmissionEmail]:
    if not submission_ids:
        return {}
    rows = db.scalars(
        select(SubmissionEmail)
        .where(SubmissionEmail.submission_id.in_(submission_ids))
        .order_by(SubmissionEmail.created_at, SubmissionEmail.id)
    )
    return {row.submission_id: row for row in rows}  # the newest per submission wins


def list_for_job(db: Session, job_id: uuid.UUID) -> list[Submission]:
    if db.get(JobOrder, job_id) is None:
        raise NotFoundError("Job not found.")
    return list(
        db.scalars(
            select(Submission)
            .where(Submission.job_id == job_id)
            .options(*load_options())
            .order_by(Submission.status_changed_at.desc(), Submission.id)
        )
    )


def list_for_candidate(
    db: Session, candidate_id: uuid.UUID, *, requirements_only: bool = False
) -> list[Submission]:
    if db.get(Candidate, candidate_id) is None:
        raise NotFoundError("Candidate not found.")
    stmt = select(Submission).where(Submission.candidate_id == candidate_id)
    if requirements_only:
        kind = select(JobOrder.id).where(JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT)
        stmt = stmt.where(Submission.job_id.in_(kind))
    return list(
        db.scalars(
            stmt.options(*load_options()).order_by(
                Submission.status_changed_at.desc(), Submission.id
            )
        )
    )


def resume_for(db: Session, submission_id: uuid.UUID) -> prepared.ResumeFile:
    """The file this submission sends: the approved tailored resume, else the consultant's own."""
    submission = get(db, submission_id)
    return prepared.resume_file(
        db, candidate_id=submission.candidate_id, tailored_resume_id=submission.tailored_resume_id
    )


# --- Status -------------------------------------------------------------------------------


def duplicate_message(candidate: Candidate, duplicate: Submission) -> str:
    where = duplicate.end_client or "this role"
    when = duplicate.applied_at.date().isoformat() if duplicate.applied_at else "earlier"
    return (
        f"{candidate.full_name} was already submitted to {where} on {when}. A consultant goes "
        "to an end client once, whichever vendor posted the role."
    )


def log(db: Session, actor: Actor, submission: Submission, action: str, **metadata: object) -> None:
    log_activity(
        db,
        actor=actor,
        action=action,
        entity_type="submission",
        entity_id=submission.id,
        metadata={
            "job_id": submission.job_id,
            "candidate_id": submission.candidate_id,
            "end_client": submission.end_client,
            **metadata,
        },
    )


def set_status(
    db: Session,
    submission: Submission,
    to: SubmissionStatus,
    *,
    actor: Actor,
    note: str | None = None,
) -> bool:
    """The one way a submission's status changes after it went out (BS6's board uses it).

    Moves between the sent statuses are free (the tracker corrects mistakes); withdrawing is
    final. Going out the first time is mark_applied(), which checks rule 18. Logs from/to.
    Returns whether anything changed; the caller commits.
    """
    current = SubmissionStatus(submission.status)
    if to == current:
        return False
    if current == SubmissionStatus.WITHDRAWN:
        raise DomainError("This submission was withdrawn.")
    if to != SubmissionStatus.WITHDRAWN and submission.applied_at is None:
        raise DomainError("Record that the consultant was applied first.")
    now = _now()
    submission.status = to
    submission.status_changed_at = now
    _stamp_milestones(submission, to, now)
    log(
        db, actor, submission, "submission.status_changed", **{"from": current, "to": to}, note=note
    )
    if submission.vendor_id is not None:
        stats.refresh_response_rate(db, submission.vendor_id)
    return True


def _stamp_milestones(submission: Submission, to: SubmissionStatus, now: datetime) -> None:
    """When it first reached each stage (BS6's funnel and vendor stats). A rejection keeps
    what was reached; a move back along the main path clears the stages after it."""
    if to in RESPONDED and submission.vendor_responded_at is None:
        submission.vendor_responded_at = now
    if (
        to in (SubmissionStatus.INTERVIEW, SubmissionStatus.PLACED)
        and not submission.interviewed_at
    ):
        submission.interviewed_at = now
    if to == SubmissionStatus.PLACED and submission.placed_at is None:
        submission.placed_at = now
    stage = _STAGES.get(to)
    if stage is not None:
        if stage < _STAGES[SubmissionStatus.VENDOR_ACK]:
            submission.vendor_responded_at = None
        if stage < _STAGES[SubmissionStatus.INTERVIEW]:
            submission.interviewed_at = None
        if stage < _STAGES[SubmissionStatus.PLACED]:
            submission.placed_at = None


def mark_applied(
    db: Session,
    submission: Submission,
    *,
    actor: Actor,
    user_id: uuid.UUID,
    via: AppliedVia,
    note: str | None = None,
    approved_submittal: bool = False,
) -> bool:
    """The profile went out: ready -> applied, after checking rule 18 under the candidate lock.
    Stops the time-to-submit clock.

    A C6 submittal (pending_approval) goes out only through its approval: submittals.approve
    and the send task of an approved email pass `approved_submittal`; every other path (the
    portal's "Applied? Yes", the Chrome extension) is refused.

    Returns False if it was already applied (a repeated confirmation). The caller commits.
    """
    candidate = lock_candidate(db, submission.candidate_id)
    submission = _locked(db, submission.id)
    if submission.applied_at is not None:
        return False
    if submission.status not in UNSENT_STATUSES:
        raise DomainError("This submission was withdrawn. Apply again to start a new one.")
    if submission.status == SubmissionStatus.PENDING_APPROVAL and not approved_submittal:
        raise DomainError("This submittal needs approval before it's sent.")
    previous = SubmissionStatus(submission.status)
    duplicate = find_duplicate(
        db,
        candidate_id=submission.candidate_id,
        end_client=submission.end_client,
        job_id=submission.job_id,
        within_days=submission.duplicate_window_days,
        exclude_id=submission.id,
    )
    if duplicate is not None:
        raise ConflictError(duplicate_message(candidate, duplicate))
    # What the trust trail shows later: the checks and the source as they were at this send.
    readiness = prepared.readiness(
        db, candidate_id=submission.candidate_id, job_id=submission.job_id
    )
    job = db.get(JobOrder, submission.job_id)
    now = _now()
    submission.status = SubmissionStatus.APPLIED
    submission.status_changed_at = now
    submission.applied_at, submission.applied_by_user_id, submission.applied_via = now, user_id, via
    if job is not None:
        submission.time_to_submit_seconds = max(0, int((now - job.received_at).total_seconds()))
    if note:
        submission.note = note
    log(
        db,
        actor,
        submission,
        "submission.applied",
        **{"from": previous, "to": SubmissionStatus.APPLIED},
        via=via,
        method=submission.method,
        source=trust.source_label(db, job) if job is not None else None,
        verification=readiness.status if readiness is not None else None,
        duplicate_check="clear",
    )
    # The requirement's Matches tab moves the consultant from Ranked to Applied.
    matching.mark_applied(db, job_id=submission.job_id, candidate_id=submission.candidate_id)
    if submission.vendor_id is not None:
        stats.refresh_response_rate(db, submission.vendor_id)
    return True


# --- Apply --------------------------------------------------------------------------------


def _live_submission(db: Session, candidate_id: uuid.UUID, job_id: uuid.UUID) -> Submission | None:
    return db.scalar(
        select(Submission)
        .where(
            Submission.candidate_id == candidate_id,
            Submission.job_id == job_id,
            Submission.status != SubmissionStatus.WITHDRAWN,
        )
        .with_for_update()
    )


def email_sender(db: Session, tenant: TenantContext) -> Sender:
    user = db.get(User, tenant.user_id)
    agency = db.get(Agency, tenant.agency_id)
    assert user is not None and agency is not None
    mailbox = get_mailbox(db, tenant.user_id)
    return Sender(
        name=user.name,
        email=mailbox.from_email if mailbox else user.email,
        agency_name=agency.name,
    )


def check_can_apply(candidate: Candidate, job: JobOrder) -> None:
    if job.status not in APPLYABLE_JOB_STATUSES:
        raise DomainError("Only an active requirement can be applied to.")
    if job.expires_at is not None and job.expires_at <= _now():
        raise DomainError("This requirement has expired.")
    if candidate.status == CandidateStatus.DO_NOT_USE:
        raise DomainError("This consultant is marked do not use.")
    if candidate.status == CandidateStatus.PLACED or candidate.bench_status == BenchStatus.PLACED:
        raise DomainError("This consultant is placed.")


def apply(
    tenant: TenantContext, job_id: uuid.UUID, candidate_id: uuid.UUID, data: ApplyIn
) -> ApplyResult:
    """Prepare (or refresh) the consultant's ready submission for this requirement."""
    db = tenant.db
    candidate = lock_candidate(db, candidate_id)
    job = db.get(JobOrder, job_id)
    if job is None:
        raise NotFoundError("Job not found.")
    check_can_apply(candidate, job)
    if not vendor_contacts.apply_unlocked(db, job):
        raise DomainError("Confirm with the vendor that the role is open before you apply.")
    end_client = data.end_client or job.end_client
    vendor_email = str(data.vendor_contact_email or job.vendor_contact_email or "") or None

    duplicate = find_duplicate(db, candidate_id=candidate.id, end_client=end_client, job_id=job.id)
    if duplicate is not None:
        raise ConflictError(duplicate_message(candidate, duplicate))
    readiness = prepared.readiness(db, candidate_id=candidate.id, job_id=job.id)
    if readiness is not None and readiness.status not in prepared.APPLY_OK:
        reasons = "; ".join(readiness.blocking) or "the checks haven't passed"
        raise DomainError(f"Fix or override the failed checks first: {reasons}.")

    submission = _live_submission(db, candidate.id, job.id)
    if submission is not None and submission.status == SubmissionStatus.PENDING_APPROVAL:
        raise ConflictError(f"{candidate.full_name}'s submittal is waiting for approval.")
    if submission is not None and submission.status != SubmissionStatus.READY:
        raise ConflictError(f"{candidate.full_name} was already applied to this requirement.")
    created = submission is None
    if submission is None:
        submission = Submission(
            candidate_id=candidate.id, job_id=job.id, created_by_user_id=tenant.user_id
        )
        db.add(submission)
    method = requirement.resolve_method(job, vendor_email)
    rate_unit = (data.rate_unit or RateUnit.HOUR) if data.rate_submitted is not None else None
    values = {
        "end_client": end_client,
        "end_client_key": end_client_key(end_client),
        "vendor_id": job.vendor_id,
        "vendor_contact_email": vendor_email,
        "posting_url": requirement.safe_url(job.posting_url),
        "method": method,
        "rate_submitted": data.rate_submitted,
        "rate_unit": rate_unit,
        "tailored_resume_id": readiness.tailored_resume_id if readiness else None,
        "note": data.note or None,
    }
    changed = [name for name, value in values.items() if getattr(submission, name) != value]
    for name in changed:
        setattr(submission, name, values[name])
    if data.rtr_confirmed and submission.rtr_confirmed_at is None:
        submission.rtr_confirmed_at, submission.rtr_confirmed_by_user_id = _now(), tenant.user_id
        changed.append("rtr_confirmed_at")
    elif not data.rtr_confirmed and submission.rtr_confirmed_at is not None:
        submission.rtr_confirmed_at, submission.rtr_confirmed_by_user_id = None, None
        changed.append("rtr_confirmed_at")
    if created or changed:
        db.flush()
        log(
            db,
            tenant.actor,
            submission,
            "submission.created" if created else "submission.updated",
            method=method,
            fields=sorted(changed) if not created else None,
        )
        db.commit()

    submission = get(db, submission.id)
    sender = email_sender(db, tenant)
    draft = vendor_email_draft(
        candidate=submission.candidate,
        job=submission.job,
        submission=submission,
        sender=sender,
        vendor_contact_name=job.vendor_contact_name,
    )
    mailbox = get_mailbox(db, tenant.user_id)
    return ApplyResult(
        submission=submission,
        target=requirement.apply_target(method, submission.posting_url),
        resume=prepared.resume_summary(
            db, candidate_id=candidate.id, tailored_resume_id=submission.tailored_resume_id
        ),
        email_draft=draft,
        from_email=mailbox.from_email if mailbox else None,
        readiness=readiness,
    )


def confirm_applied(
    tenant: TenantContext, submission_id: uuid.UUID, note: str | None
) -> Submission:
    """ "Applied? Yes": the recruiter applied on the site (or as the vendor asked)."""
    db = tenant.db
    submission = _locked(db, submission_id)
    if mark_applied(
        db, submission, actor=tenant.actor, user_id=tenant.user_id, via=AppliedVia.PORTAL, note=note
    ):
        db.commit()
    return get(db, submission_id)


def withdraw(tenant: TenantContext, submission_id: uuid.UUID, reason: str) -> Submission:
    db = tenant.db
    submission = _locked(db, submission_id)
    if submission.status == SubmissionStatus.PENDING_APPROVAL:
        # Withdrawing a waiting C6 submittal is rejecting it: the approvers' call.
        job = db.get(JobOrder, submission.job_id)
        if not (tenant.is_admin or (job is not None and job.owner_user_id == tenant.user_id)):
            raise PermissionDeniedError(
                "Only an owner, an admin or the job's recruiter can reject a submittal."
            )
    if set_status(db, submission, SubmissionStatus.WITHDRAWN, actor=tenant.actor, note=reason):
        db.commit()
    return get(db, submission_id)


def change_status(
    tenant: TenantContext,
    submission_id: uuid.UUID,
    to: SubmissionStatus,
    note: str | None,
    placement: PlacementIn | None = None,
) -> Submission:
    """A tracker move after the profile went out. Applying and withdrawing have their own.
    Moving to `placed` can record the placement (start date, rates) in the same step."""
    if to in (*UNSENT_STATUSES, SubmissionStatus.WITHDRAWN):
        raise DomainError("Use Apply or Withdraw for that.")
    if placement is not None and to != SubmissionStatus.PLACED:
        raise DomainError("A start date goes with the placed status.")
    db = tenant.db
    submission = _locked(db, submission_id)
    changed = set_status(db, submission, to, actor=tenant.actor, note=note)
    if placement is not None:
        placements.record(db, submission, placement, actor=tenant.actor, user_id=tenant.user_id)
        changed = True
    if changed:
        db.commit()
    return get(db, submission_id)
