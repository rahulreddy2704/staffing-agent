"""Submittal packs and the approval queue (C6). No HTTP.

A submittal is a BS5 submission in `pending_approval` with a pack. Making one builds the pack
(the client-ready resume and the write-up) and checks the duplicate guard: the same candidate
can't go to the same client within the agency's window (BS5's rule-18 check, limited to that
many days). Approving sends it from the approver's mailbox through BS5's vendor-email sender,
or marks it sent for a portal/VMS download; either way BS5's mark_applied() moves it to
`applied` ("sent"), logs it and stops the time-to-submit clock. After that, status changes
are BS6's set_status() under client-facing names.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, DomainError, NotFoundError, PermissionDeniedError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate, RateUnit
from app.modules.clients.models import Client
from app.modules.jobs.models import ApplyMethod, JobKind, JobOrder
from app.modules.nudges.schemas import PlacementIn
from app.modules.submissions import sending
from app.modules.submissions import service as submissions
from app.modules.submissions.duplicates import end_client_key, find_duplicate
from app.modules.submissions.models import (
    UNSENT_STATUSES,
    AppliedVia,
    EmailStatus,
    Submission,
    SubmissionEmail,
    SubmissionStatus,
)
from app.modules.submissions.schemas import EmailSendIn
from app.modules.submittals import agency_settings, writeup
from app.modules.submittals import pack as pack_builder
from app.modules.submittals.content import strip_contact_text
from app.modules.submittals.export import approved_resume, pack_of
from app.modules.submittals.models import Delivery, SubmittalPack
from app.modules.submittals.schemas import (
    ApproveIn,
    MovableStatus,
    QueueFilter,
    SubmittalEditIn,
    SubmittalIn,
)

TO_STATUS: dict[str, SubmissionStatus] = {
    "sent": SubmissionStatus.APPLIED,
    "client_reviewing": SubmissionStatus.VENDOR_ACK,
    "interview": SubmissionStatus.INTERVIEW,
    "rejected": SubmissionStatus.REJECTED,
    "placed": SubmissionStatus.PLACED,
}
CLIENT_STATUS = {status.value: name for name, status in TO_STATUS.items()}


def _now() -> datetime:
    return datetime.now(UTC)


def client_status(status: SubmissionStatus | str) -> str:
    return CLIENT_STATUS.get(SubmissionStatus(status).value, SubmissionStatus(status).value)


def can_approve(tenant: TenantContext, job: JobOrder) -> bool:
    """Owners and admins approve any submittal; a recruiter, those on jobs they own."""
    return tenant.is_admin or job.owner_user_id == tenant.user_id


def _settings(db: Session, agency_id: uuid.UUID) -> agency_settings.SubmittalSettings:
    agency = db.get(Agency, agency_id)
    assert agency is not None
    return agency_settings.load(agency)


# --- Loading --------------------------------------------------------------------------------


def get(db: Session, submission_id: uuid.UUID) -> tuple[Submission, SubmittalPack]:
    submission = submissions.get(db, submission_id)
    pack = pack_of(db, submission_id)
    if pack is None:
        raise NotFoundError("Submittal not found.")
    db.refresh(pack)
    return submission, pack


def _locked_pack(db: Session, submission_id: uuid.UUID) -> tuple[Submission, SubmittalPack]:
    """Lock order: candidate, submission, pack (as BS5's sender locks candidate, submission)."""
    submission, _ = get(db, submission_id)
    submissions.lock_candidate(db, submission.candidate_id)
    locked = db.scalar(
        select(Submission)
        .where(Submission.id == submission_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    pack = db.scalar(
        select(SubmittalPack)
        .where(SubmittalPack.submission_id == submission_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert locked is not None and pack is not None
    return locked, pack


def queued_email(db: Session, submission_id: uuid.UUID) -> SubmissionEmail | None:
    return db.scalar(
        select(SubmissionEmail).where(
            SubmissionEmail.submission_id == submission_id,
            SubmissionEmail.status == EmailStatus.QUEUED,
        )
    )


def list_queue(
    tenant: TenantContext, which: QueueFilter, limit: int, offset: int
) -> tuple[list[Submission], int, int]:
    """Submittals, newest change first: waiting for approval, sent, or all. Also the number
    waiting, for the queue's badge."""
    db = tenant.db
    base = select(Submission).join(SubmittalPack, SubmittalPack.submission_id == Submission.id)
    if which == "pending":
        base = base.where(Submission.status == SubmissionStatus.PENDING_APPROVAL)
    elif which == "sent":
        base = base.where(Submission.applied_at.is_not(None))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    pending = (
        db.scalar(
            select(func.count())
            .select_from(Submission)
            .join(SubmittalPack, SubmittalPack.submission_id == Submission.id)
            .where(Submission.status == SubmissionStatus.PENDING_APPROVAL)
        )
        or 0
    )
    rows = db.scalars(
        base.options(*submissions.load_options())
        .order_by(Submission.status_changed_at.desc(), Submission.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total, pending


def packs_for(db: Session, submission_ids: list[uuid.UUID]) -> dict[uuid.UUID, SubmittalPack]:
    if not submission_ids:
        return {}
    rows = db.scalars(select(SubmittalPack).where(SubmittalPack.submission_id.in_(submission_ids)))
    return {pack.submission_id: pack for pack in rows}


# --- Making the pack ------------------------------------------------------------------------


def duplicate_message(candidate: Candidate, duplicate: Submission, days: int) -> str:
    where = duplicate.end_client or "this role"
    when = duplicate.applied_at.date().isoformat() if duplicate.applied_at else "earlier"
    return (
        f"{candidate.full_name} was already submitted to {where} on {when}, within the "
        f"agency's {days}-day window."
    )


def create(
    tenant: TenantContext, job_id: uuid.UUID, candidate_id: uuid.UUID, data: SubmittalIn
) -> tuple[Submission, bool]:
    """Make the candidate's submittal for a client job: pending approval. Returns it and
    whether a pack was built: one already waiting is returned as it is, unless `remake` asks
    to rebuild it (which keeps the approver's edits and the submitted rate)."""
    db = tenant.db
    candidate = submissions.lock_candidate(db, candidate_id)
    job = db.get(JobOrder, job_id)
    if job is None:
        raise NotFoundError("Job not found.")
    if job.kind != JobKind.CLIENT_JOB_ORDER:
        raise DomainError("Submittals are for client job orders. Use Apply for a requirement.")
    submissions.check_can_apply(candidate, job)
    client = db.get(Client, job.client_id) if job.client_id else None
    # A placeholder end client ("Confidential") names nobody: the agency's client does.
    named = end_client_key(job.end_client) is not None
    end_client = job.end_client if named or client is None else client.name
    window = _settings(db, tenant.agency_id).duplicate_window_days
    duplicate = find_duplicate(
        db, candidate_id=candidate.id, end_client=end_client, job_id=job.id, within_days=window
    )
    if duplicate is not None:
        raise ConflictError(duplicate_message(candidate, duplicate, window))

    submission = db.scalar(
        select(Submission)
        .where(
            Submission.candidate_id == candidate.id,
            Submission.job_id == job.id,
            Submission.status != SubmissionStatus.WITHDRAWN,
        )
        .with_for_update()
    )
    if submission is not None and submission.status not in UNSENT_STATUSES:
        raise ConflictError(f"{candidate.full_name} was already submitted to this job.")
    if submission is not None and queued_email(db, submission.id) is not None:
        raise ConflictError("This submittal is being sent.")
    old = pack_of(db, submission.id) if submission is not None else None
    if old is not None and not data.remake:
        return submissions.get(db, submission.id), False
    if submission is None:
        submission = Submission(
            candidate_id=candidate.id, job_id=job.id, created_by_user_id=tenant.user_id
        )
        db.add(submission)
    previous = submission.status
    contact = next((c for c in (client.contacts if client else []) if c.get("email")), None)
    submission.status = SubmissionStatus.PENDING_APPROVAL
    submission.status_changed_at = _now()
    submission.end_client, submission.end_client_key = end_client, end_client_key(end_client)
    submission.vendor_id = job.vendor_id
    submission.method = ApplyMethod.EMAIL if contact else ApplyMethod.UNKNOWN
    submission.vendor_contact_email = contact["email"] if contact else None
    if old is None or "rate_submitted" in data.model_fields_set:
        submission.rate_submitted = data.rate_submitted
        submission.rate_unit = (
            (data.rate_unit or RateUnit.HOUR) if data.rate_submitted is not None else None
        )
    submission.duplicate_window_days = window
    db.flush()

    built, elapsed, facts = pack_builder.build(db, candidate, job, submission)
    pack = old
    remade = pack is not None
    if pack is not None:
        pack_builder.keep_edits(pack, built, facts)
    if pack is None:
        built.submission_id, built.created_by_user_id = submission.id, tenant.user_id
        db.add(built)
        pack = built
    else:
        for name in (
            "resume_content", "resume_source", "writeup", "blocked", "mode", "warning",
            "prompt_id", "model", "generation_ms", "generated_at",
        ):  # fmt: skip
            setattr(pack, name, getattr(built, name))
        pack.approved_at = pack.approved_by_user_id = pack.delivery = None
        pack.edited_at = pack.edited_by_user_id = pack.decision_note = None
    db.flush()
    submissions.log(
        db,
        tenant.actor,
        submission,
        "submittal.regenerated" if remade else "submittal.created",
        **{"from": previous, "to": SubmissionStatus.PENDING_APPROVAL},
        mode=pack.mode,
        generation_ms=elapsed,
        blocked=len(pack.blocked),
    )
    db.commit()
    return submissions.get(db, submission.id), True


# --- The queue ------------------------------------------------------------------------------


def _editable(db: Session, submission: Submission) -> None:
    if submission.status != SubmissionStatus.PENDING_APPROVAL:
        raise DomainError("Only a submittal waiting for approval can be changed.")
    if queued_email(db, submission.id) is not None:
        raise ConflictError("This submittal is being sent.")


def _fit_lines(
    facts: writeup.Facts, current: list[dict[str, object]], lines: list[str]
) -> list[dict[str, object]]:
    """The approver's fit lines: unchanged ones keep their sources, new wording is traced."""
    by_text = {str(item["text"]): item for item in current}
    result = []
    evidence = writeup.whole(facts)
    for number, text in enumerate(lines, start=1):
        text = " ".join(text.split())
        if text in by_text:
            result.append(by_text[text])
            continue
        reason = writeup.check_line(facts, text, evidence)
        if reason:
            raise DomainError(f"Line {number}: {reason}")
        result.append({"text": text, "sources": ["resume"], "origin": "recruiter"})
    return result


def edit(tenant: TenantContext, submission_id: uuid.UUID, data: SubmittalEditIn) -> Submission:
    db = tenant.db
    submission, pack = _locked_pack(db, submission_id)
    _editable(db, submission)
    content = dict(pack.writeup)
    changed = sorted(data.model_fields_set)
    if "fit" in data.model_fields_set and data.fit is not None:
        candidate = db.get(Candidate, submission.candidate_id)
        job = db.get(JobOrder, submission.job_id)
        assert candidate is not None and job is not None
        facts, _ = pack_builder.facts_for(db, candidate, job, submission)
        lines = [strip_contact_text(line, facts.contacts) for line in data.fit]
        content["fit"] = _fit_lines(facts, list(content.get("fit") or []), [x for x in lines if x])
    for name in pack_builder.FACT_FIELDS:
        if name in data.model_fields_set:
            # Contact details never reach the client, even typed in by the approver.
            value = strip_contact_text(getattr(data, name) or "")
            content[name] = {"text": value, "source": "recruiter"} if value else None
    if not changed:
        return submissions.get(db, submission.id)
    pack.writeup = content
    pack.edited_at, pack.edited_by_user_id = _now(), tenant.user_id
    pack.approved_at = pack.approved_by_user_id = pack.delivery = None
    submissions.log(db, tenant.actor, submission, "submittal.edited", fields=changed)
    db.commit()
    return submissions.get(db, submission.id)


def _approver(tenant: TenantContext, submission: Submission) -> None:
    job = tenant.db.get(JobOrder, submission.job_id)
    assert job is not None
    if not can_approve(tenant, job):
        raise PermissionDeniedError(
            "Only an owner, an admin or the job's recruiter can approve or reject submittals."
        )


def approve(tenant: TenantContext, submission_id: uuid.UUID, data: ApproveIn) -> Submission:
    """Approve and send: email the client from the approver's mailbox (BS5's sender, which
    marks it sent once the email is out), or mark it sent for a portal/VMS download."""
    db = tenant.db
    submission, pack = _locked_pack(db, submission_id)
    _approver(tenant, submission)
    _editable(db, submission)
    if data.version != pack.version:
        raise ConflictError("This submittal changed since you opened it. Review it again.")
    # The candidate or job may have changed while the pack waited (do not use, placed, closed).
    candidate, job = db.get(Candidate, submission.candidate_id), db.get(JobOrder, submission.job_id)
    assert candidate is not None and job is not None
    submissions.check_can_apply(candidate, job)
    pack.approved_at, pack.approved_by_user_id, pack.delivery = (
        _now(),
        tenant.user_id,
        data.delivery,
    )
    pack.decision_note = None
    submissions.log(db, tenant.actor, submission, "submittal.approved", delivery=data.delivery)
    if data.delivery == Delivery.EMAIL:
        # Made here, so a resume that can't be rendered fails now, not in the send task.
        approved_resume(db, submission.id)
        assert data.to and data.subject and data.body
        email = EmailSendIn(to=data.to, cc=data.cc, subject=data.subject, body=data.body)
        sending.queue_email(tenant, submission.id, email, approved_submittal=True)
    else:
        submissions.mark_applied(
            db,
            submission,
            actor=tenant.actor,
            user_id=tenant.user_id,
            via=AppliedVia.PORTAL,
            approved_submittal=True,
        )
        db.commit()
    return submissions.get(db, submission_id)


def reject(tenant: TenantContext, submission_id: uuid.UUID, reason: str) -> Submission:
    """Turned down in the queue: withdrawn before anything reached the client."""
    db = tenant.db
    submission, pack = _locked_pack(db, submission_id)
    _approver(tenant, submission)
    _editable(db, submission)
    pack.decision_note = reason
    submissions.set_status(
        db, submission, SubmissionStatus.WITHDRAWN, actor=tenant.actor, note=reason
    )
    submissions.log(db, tenant.actor, submission, "submittal.rejected", reason=reason)
    db.commit()
    return submissions.get(db, submission_id)


def move(
    tenant: TenantContext,
    submission_id: uuid.UUID,
    to: MovableStatus,
    note: str | None,
    placement: PlacementIn | None = None,
) -> Submission:
    """Status tracking after it went out: sent -> client reviewing -> interview / rejected.
    `placed` can carry the placement's start date and rates."""
    get(tenant.db, submission_id)
    return submissions.change_status(tenant, submission_id, TO_STATUS[to], note, placement)


# --- Settings -------------------------------------------------------------------------------


def settings_view(tenant: TenantContext) -> agency_settings.SubmittalSettings:
    return _settings(tenant.db, tenant.agency_id)


def update_settings(tenant: TenantContext, days: int) -> agency_settings.SubmittalSettings:
    db = tenant.db
    agency = db.scalar(select(Agency).where(Agency.id == tenant.agency_id).with_for_update())
    assert agency is not None
    settings = agency_settings.SubmittalSettings(duplicate_window_days=days)
    agency_settings.store(agency, settings)
    log_activity(
        db,
        actor=tenant.actor,
        action="agency.submittal_settings_updated",
        entity_type="agency",
        entity_id=agency.id,
        metadata={"duplicate_window_days": days},
    )
    db.commit()
    return settings
