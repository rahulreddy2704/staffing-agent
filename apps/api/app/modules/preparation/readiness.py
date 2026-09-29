"""Can this consultant be applied to this job now? What BS5's Apply button asks.

apply_readiness() re-runs the checklist at call time and compares it with the latest
verification recorded in the prepare panel:
- not_verified: the panel was never opened for this pair (no verification recorded);
- passed: no check fails;
- overridden: every failing check is one a recruiter overrode, for the same reason;
- failed: something fails that nobody overrode (listed in `blocking`).
It also names the approved tailored resume to send. It writes nothing.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.preparation.checks import CheckResult, run_checks
from app.modules.preparation.models import TailoredResume, TailoringStatus, Verification

ReadinessStatus = Literal["passed", "overridden", "failed", "not_verified"]


@dataclass(frozen=True, slots=True)
class ApplyReadiness:
    status: ReadinessStatus
    verification_id: uuid.UUID | None
    # The newest approved tailored resume for this job, if any.
    tailored_resume_id: uuid.UUID | None
    # One line per failing check nobody overrode ("rate: $85/hr minimum is above ...").
    blocking: list[str]
    checks: list[CheckResult]


def latest_verification(
    db: Session, candidate_id: uuid.UUID, job_id: uuid.UUID
) -> Verification | None:
    return db.scalar(
        select(Verification)
        .where(Verification.candidate_id == candidate_id, Verification.job_id == job_id)
        .order_by(Verification.created_at.desc(), Verification.id.desc())
        .limit(1)
    )


def approved_resume_id(db: Session, candidate_id: uuid.UUID, job_id: uuid.UUID) -> uuid.UUID | None:
    return db.scalar(
        select(TailoredResume.id)
        .where(
            TailoredResume.candidate_id == candidate_id,
            TailoredResume.job_id == job_id,
            TailoredResume.status == TailoringStatus.APPROVED,
        )
        .order_by(TailoredResume.approved_at.desc())
        .limit(1)
    )


def evaluate(
    checks: list[CheckResult], verification: Verification | None
) -> tuple[ReadinessStatus, list[str]]:
    failing = [check.key for check in checks if check.status == "failed"]
    if verification is None:
        return "not_verified", failing or ["Open the prepare panel to verify this consultant."]
    if not failing:
        return "passed", []
    accepted = set(verification.overridden_checks or [])
    uncovered = [key for key in failing if key not in accepted]
    return ("overridden", []) if not uncovered else ("failed", uncovered)


def apply_readiness(
    db: Session, *, candidate_id: uuid.UUID, job_id: uuid.UUID, now: datetime | None = None
) -> ApplyReadiness:
    candidate = db.get(Candidate, candidate_id)
    job = db.get(JobOrder, job_id)
    if candidate is None or job is None:
        raise NotFoundError("Candidate or job not found.")
    checks = run_checks(db, candidate, job, now=now)
    verification = latest_verification(db, candidate_id, job_id)
    status, blocking = evaluate(checks, verification)
    return ApplyReadiness(
        status=status,
        verification_id=verification.id if verification else None,
        tailored_resume_id=approved_resume_id(db, candidate_id, job_id),
        blocking=blocking,
        checks=checks,
    )
