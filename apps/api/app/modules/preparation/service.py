"""Prepare & verify (BS4): the panel's data and every action in it. No HTTP here.

Opening the panel (open_preparation) records a verification and starts tailoring when the
pair has no tailored resume yet. Tailoring runs in a Celery task (run_tailoring): it reads
the base resume, closes the session for the AI call, then saves the result.

Overrides: a recruiter accepts the failing checks with a reason (logged). A later re-check
keeps the override for failures that are exactly the same; a new or changed failure blocks
again.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import run_after_commit
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import User
from app.modules.candidates.models import Candidate, CandidateResume
from app.modules.jobs.models import JobOrder
from app.modules.preparation import changes, checks, export
from app.modules.preparation.models import (
    RtrConfirmation,
    RtrMethod,
    TailoredResume,
    TailoringMode,
    TailoringStatus,
    Verification,
)
from app.modules.preparation.readiness import ApplyReadiness, apply_readiness, latest_verification
from app.modules.preparation.sections import read_base_resume
from app.modules.preparation.tailoring import JobFocus, tailor

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Preparation:
    candidate: Candidate
    job: JobOrder
    base_resume: CandidateResume | None
    tailored: TailoredResume | None
    verification: Verification | None
    rtr: RtrConfirmation | None
    readiness: ApplyReadiness


def _pair(db: Session, job_id: uuid.UUID, candidate_id: uuid.UUID) -> tuple[Candidate, JobOrder]:
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise NotFoundError("Candidate not found.")
    job = db.get(JobOrder, job_id)
    if job is None:
        raise NotFoundError("Job not found.")
    return candidate, job


def latest_tailored(
    db: Session, candidate_id: uuid.UUID, job_id: uuid.UUID
) -> TailoredResume | None:
    return db.scalar(
        select(TailoredResume)
        .where(TailoredResume.candidate_id == candidate_id, TailoredResume.job_id == job_id)
        .order_by(TailoredResume.created_at.desc(), TailoredResume.id.desc())
        .limit(1)
    )


def get_preparation(
    tenant: TenantContext, job_id: uuid.UUID, candidate_id: uuid.UUID
) -> Preparation:
    db = tenant.db
    candidate, job = _pair(db, job_id, candidate_id)
    return Preparation(
        candidate=candidate,
        job=job,
        base_resume=checks.base_resume(db, candidate.id),
        tailored=latest_tailored(db, candidate.id, job.id),
        verification=latest_verification(db, candidate.id, job.id),
        rtr=checks.rtr_of(db, candidate.id, job.id),
        readiness=apply_readiness(db, candidate_id=candidate.id, job_id=job.id),
    )


def open_preparation(
    tenant: TenantContext, job_id: uuid.UUID, candidate_id: uuid.UUID
) -> Preparation:
    """What the panel calls when it opens: re-check, and tailor if nothing is tailored yet."""
    db = tenant.db
    candidate, job = _pair(db, job_id, candidate_id)
    _record_verification(db, tenant.actor, tenant.user_id, candidate, job)
    resume = checks.base_resume(db, candidate.id)
    if resume is not None and latest_tailored(db, candidate.id, job.id) is None:
        _start_tailoring(db, tenant, candidate, job, resume)
    db.commit()
    return get_preparation(tenant, job_id, candidate_id)


# --- Verification ---------------------------------------------------------------------------


def _record_verification(
    db: Session, actor: Actor, user_id: uuid.UUID | None, candidate: Candidate, job: JobOrder
) -> Verification:
    results = checks.run_checks(db, candidate, job)
    failing = [check.key for check in results if check.status == "failed"]
    verification = Verification(
        id=uuid.uuid4(),
        candidate_id=candidate.id,
        job_id=job.id,
        checks=[check.as_json() for check in results],
        passed_all=not failing,
        created_by_user_id=user_id,
    )
    previous = latest_verification(db, candidate.id, job.id)
    kept = [key for key in failing if previous and key in (previous.overridden_checks or [])]
    if previous is not None and previous.overridden_by_user_id and kept:
        verification.overridden_by_user_id = previous.overridden_by_user_id
        verification.override_reason = previous.override_reason
        verification.overridden_at = previous.overridden_at
        verification.overridden_checks = kept
    db.add(verification)
    log_activity(
        db,
        actor=actor,
        action="verification.recorded",
        entity_type="candidate",
        entity_id=candidate.id,
        metadata={
            "job_id": job.id,
            "verification_id": verification.id,
            "passed_all": verification.passed_all,
            "failed": [check.name for check in results if check.status == "failed"],
            "override_kept": kept,
        },
    )
    return verification


def verify(tenant: TenantContext, job_id: uuid.UUID, candidate_id: uuid.UUID) -> Verification:
    candidate, job = _pair(tenant.db, job_id, candidate_id)
    verification = _record_verification(tenant.db, tenant.actor, tenant.user_id, candidate, job)
    tenant.db.commit()
    return verification


def override(tenant: TenantContext, verification_id: uuid.UUID, reason: str) -> Verification:
    db = tenant.db
    verification = db.scalar(
        select(Verification).where(Verification.id == verification_id).with_for_update()
    )
    if verification is None:
        raise NotFoundError("Verification not found.")
    latest = latest_verification(db, verification.candidate_id, verification.job_id)
    if latest is None or latest.id != verification.id:
        raise ConflictError("These checks are out of date. Re-check, then override.")
    failing = [
        f"{check['name']}: {check['detail']}"
        for check in verification.checks
        if check.get("status") == "failed"
    ]
    if not failing:
        raise ConflictError("No check failed, so there's nothing to override.")
    reason = " ".join(reason.split())
    if len(reason) < 5:
        raise DomainError("Say why these checks can be overridden.")
    verification.overridden_by_user_id = tenant.user_id
    verification.override_reason = reason
    verification.overridden_at = _now()
    verification.overridden_checks = failing
    log_activity(
        db,
        actor=tenant.actor,
        action="verification.overridden",
        entity_type="candidate",
        entity_id=verification.candidate_id,
        metadata={
            "job_id": verification.job_id,
            "verification_id": verification.id,
            "reason": reason,
            "checks": failing,
        },
    )
    db.commit()
    return verification


# --- Right to represent ---------------------------------------------------------------------


def confirm_rtr(
    tenant: TenantContext,
    job_id: uuid.UUID,
    candidate_id: uuid.UUID,
    *,
    method: RtrMethod,
    note: str | None,
) -> RtrConfirmation:
    db = tenant.db
    candidate, job = _pair(db, job_id, candidate_id)
    rtr = checks.rtr_of(db, candidate.id, job.id)
    if rtr is None:
        rtr = RtrConfirmation(id=uuid.uuid4(), candidate_id=candidate.id, job_id=job.id)
        db.add(rtr)
    rtr.method = method
    rtr.note = note or None
    rtr.confirmed_by_user_id = tenant.user_id
    rtr.confirmed_at = _now()
    log_activity(
        db,
        actor=tenant.actor,
        action="rtr.confirmed",
        entity_type="candidate",
        entity_id=candidate.id,
        metadata={"job_id": job.id, "method": method, "note": rtr.note},
    )
    db.commit()
    return rtr


def withdraw_rtr(tenant: TenantContext, job_id: uuid.UUID, candidate_id: uuid.UUID) -> None:
    db = tenant.db
    candidate, job = _pair(db, job_id, candidate_id)
    rtr = checks.rtr_of(db, candidate.id, job.id)
    if rtr is None:
        raise NotFoundError("No right to represent is on record for this job.")
    db.delete(rtr)
    log_activity(
        db,
        actor=tenant.actor,
        action="rtr.withdrawn",
        entity_type="candidate",
        entity_id=candidate.id,
        metadata={"job_id": job.id},
    )
    db.commit()


def people(db: Session, *objects: object) -> dict[uuid.UUID, User]:
    """The users named on these rows (approver, overrider, RTR confirmer), for display."""
    ids = {
        getattr(obj, name)
        for obj in objects
        if obj is not None
        for name in ("approved_by_user_id", "overridden_by_user_id", "confirmed_by_user_id")
        if getattr(obj, name, None) is not None
    }
    if not ids:
        return {}
    return {user.id: user for user in db.scalars(select(User).where(User.id.in_(ids)))}


# --- Tailoring ------------------------------------------------------------------------------


def _enqueue(db: Session, agency_id: uuid.UUID, tailored_id: uuid.UUID) -> None:
    from app.modules.preparation.tasks import tailor_resume

    args = (str(agency_id), str(tailored_id))
    run_after_commit(db, lambda: tailor_resume.delay(*args))


def _start_tailoring(
    db: Session,
    tenant: TenantContext,
    candidate: Candidate,
    job: JobOrder,
    resume: CandidateResume,
) -> TailoredResume:
    tailored = TailoredResume(
        id=uuid.uuid4(),
        candidate_id=candidate.id,
        job_id=job.id,
        base_resume_id=resume.id,
        status=TailoringStatus.GENERATING,
        created_by_user_id=tenant.user_id,
    )
    db.add(tailored)
    log_activity(
        db,
        actor=tenant.actor,
        action="tailored_resume.requested",
        entity_type="candidate",
        entity_id=candidate.id,
        metadata={"job_id": job.id, "tailored_resume_id": tailored.id, "base_resume_id": resume.id},
    )
    _enqueue(db, tenant.agency_id, tailored.id)
    return tailored


def request_tailoring(
    tenant: TenantContext, job_id: uuid.UUID, candidate_id: uuid.UUID
) -> TailoredResume:
    db = tenant.db
    candidate, job = _pair(db, job_id, candidate_id)
    latest = latest_tailored(db, candidate.id, job.id)
    if latest is not None and latest.status is TailoringStatus.GENERATING:
        raise ConflictError("A tailored resume is already being prepared.")
    resume = checks.base_resume(db, candidate.id)
    if resume is None:
        raise ConflictError("Upload a resume for this consultant first.")
    tailored = _start_tailoring(db, tenant, candidate, job, resume)
    db.commit()
    return tailored


def run_tailoring(agency_id: uuid.UUID, tailored_id: uuid.UUID) -> None:
    """The Celery task body. The AI call runs with no database session open."""
    with tenant_session(agency_id) as db:
        tailored = db.get(TailoredResume, tailored_id)
        if tailored is None or tailored.status is not TailoringStatus.GENERATING:
            return
        candidate = db.get(Candidate, tailored.candidate_id)
        job = db.get(JobOrder, tailored.job_id)
        resume = db.get(CandidateResume, tailored.base_resume_id)
        if candidate is None or job is None or resume is None:
            _fail(db, tailored, "The consultant, job or resume was removed.")
            return
        base = read_base_resume(candidate, resume)
        focus = JobFocus.from_job(job)
        db.rollback()
    try:
        result = tailor(base, focus)
    except Exception:
        logger.exception("tailoring crashed tailored_resume_id=%s", tailored_id)
        with tenant_session(agency_id) as db:
            tailored = db.get(TailoredResume, tailored_id)
            if tailored is not None and tailored.status is TailoringStatus.GENERATING:
                _fail(db, tailored, "Tailoring failed. Try again.")
        return
    with tenant_session(agency_id) as db:
        tailored = db.get(TailoredResume, tailored_id)
        if tailored is None or tailored.status is not TailoringStatus.GENERATING:
            return
        tailored.status = TailoringStatus.DRAFT
        tailored.mode = result.mode
        tailored.content = result.content
        tailored.diff = changes.compute_diff(base, result.content)
        tailored.blocked = result.blocked
        tailored.warning = result.warning
        tailored.prompt_id = result.prompt_id
        tailored.model = result.model
        counts = tailored.diff["counts"]
        log_activity(
            db,
            actor=Actor.ai() if result.mode is TailoringMode.AI else Actor.system(),
            action="tailored_resume.generated",
            entity_type="candidate",
            entity_id=tailored.candidate_id,
            metadata={
                "job_id": tailored.job_id,
                "tailored_resume_id": tailored.id,
                "mode": result.mode,
                "reworded": counts["reworded"],
                "blocked": len(result.blocked),
                "prompt_id": result.prompt_id,
            },
        )
        db.commit()


def _fail(db: Session, tailored: TailoredResume, message: str) -> None:
    tailored.status = TailoringStatus.FAILED
    tailored.error = message
    log_activity(
        db,
        actor=Actor.system(),
        action="tailored_resume.failed",
        entity_type="candidate",
        entity_id=tailored.candidate_id,
        metadata={"job_id": tailored.job_id, "tailored_resume_id": tailored.id, "error": message},
    )
    db.commit()


def _get_tailored(db: Session, tailored_id: uuid.UUID, *, lock: bool = False) -> TailoredResume:
    stmt = select(TailoredResume).where(TailoredResume.id == tailored_id)
    tailored = db.scalar(stmt.with_for_update() if lock else stmt)
    if tailored is None:
        raise NotFoundError("Tailored resume not found.")
    return tailored


def get_tailored(tenant: TenantContext, tailored_id: uuid.UUID) -> TailoredResume:
    return _get_tailored(tenant.db, tailored_id)


def update_tailored(
    tenant: TenantContext,
    tailored_id: uuid.UUID,
    *,
    summary: str | None = None,
    skills: list[str] | None = None,
    bullets: dict[str, str | None] | None = None,
    hidden: list[str] | None = None,
) -> TailoredResume:
    db = tenant.db
    tailored = _get_tailored(db, tailored_id, lock=True)
    if tailored.status is TailoringStatus.APPROVED:
        raise ConflictError("An approved resume can't be changed. Tailor it again to edit.")
    if tailored.status is not TailoringStatus.DRAFT:
        raise ConflictError("This tailored resume isn't ready to edit.")
    candidate = db.get(Candidate, tailored.candidate_id)
    job = db.get(JobOrder, tailored.job_id)
    resume = db.get(CandidateResume, tailored.base_resume_id)
    if candidate is None or job is None or resume is None:
        raise NotFoundError("The consultant, job or resume was removed.")
    base = read_base_resume(candidate, resume)
    content = changes.apply_edits(
        base,
        JobFocus.from_job(job),
        tailored.content,
        summary=summary,
        skills=skills,
        bullets=bullets,
        hidden=hidden,
    )
    tailored.content = content
    tailored.diff = changes.compute_diff(base, content)
    tailored.edited_at = _now()
    edited = [
        name
        for name, value in (("summary", summary), ("skills", skills), ("bullets", bullets),
                            ("hidden", hidden))
        if value is not None
    ]  # fmt: skip
    log_activity(
        db,
        actor=tenant.actor,
        action="tailored_resume.edited",
        entity_type="candidate",
        entity_id=tailored.candidate_id,
        metadata={"job_id": tailored.job_id, "tailored_resume_id": tailored.id, "fields": edited},
    )
    db.commit()
    return tailored


def approve_tailored(tenant: TenantContext, tailored_id: uuid.UUID) -> TailoredResume:
    db = tenant.db
    tailored = _get_tailored(db, tailored_id, lock=True)
    if tailored.status is TailoringStatus.APPROVED:
        return tailored
    if tailored.status is not TailoringStatus.DRAFT:
        raise ConflictError("This tailored resume isn't ready to approve.")
    latest = latest_tailored(db, tailored.candidate_id, tailored.job_id)
    if latest is not None and latest.id != tailored.id:
        raise ConflictError("A newer tailored resume exists for this job. Approve that one.")
    tailored.status = TailoringStatus.APPROVED
    tailored.approved_by_user_id = tenant.user_id
    tailored.approved_at = _now()
    log_activity(
        db,
        actor=tenant.actor,
        action="tailored_resume.approved",
        entity_type="candidate",
        entity_id=tailored.candidate_id,
        metadata={"job_id": tailored.job_id, "tailored_resume_id": tailored.id},
    )
    db.commit()
    return tailored


def download(
    tenant: TenantContext, tailored_id: uuid.UUID, fmt: export.Format
) -> export.RenderedFile:
    """Drafts can be downloaded to preview them; BS5 sends only approved ones."""
    return export.render_tailored_resume(tenant.db, tailored_id, fmt, require_approved=False)
