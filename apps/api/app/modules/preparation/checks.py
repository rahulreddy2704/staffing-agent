"""The verification checklist run before Apply. Each check is passed, failed or unknown, with
a one-line reason; a failed check blocks Apply unless a recruiter overrides it (service.py).

- visa, tax_terms, rate, location, open: the bench fit rules (hotlists/fit.py, shared with
  matching, so the checklist and the hotlist never disagree);
- duplicate: not already sent to this end client, through any vendor (rule 18; BS5's
  submissions/duplicates.py);
- resume_fresh: the base resume was uploaded within RESUME_MAX_AGE_DAYS;
- rtr: the consultant's consent and right to represent are on record for this job;
- must_have: the resume shows every must-have skill (the C3 coverage chips).

Unknown means a value is missing (no visa on file, no tax terms on the posting): it doesn't
block, but the panel asks the recruiter to confirm it.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import User
from app.modules.candidates.models import Candidate, CandidateResume, ResumeStatus
from app.modules.hotlists import fit
from app.modules.hotlists.terms import ConsultantTerms, RequirementTerms
from app.modules.jobs.models import JobOrder
from app.modules.matching.skills import CandidateSkills
from app.modules.preparation.models import RtrConfirmation, RtrMethod

RESUME_MAX_AGE_DAYS = 60
# Rule 18 blocks a repeat to the same end client at any time; set a number of days to limit it.
DUPLICATE_WINDOW_DAYS: int | None = None

Status = Literal["passed", "failed", "unknown"]
LABELS = {
    "visa": "Visa allowed for this role",
    "tax_terms": "C2C / tax terms allowed",
    "rate": "Rate within both ranges",
    "location": "Location, relocation or remote fits",
    "duplicate": "Not already submitted to this end client",
    "resume_fresh": "Resume updated recently",
    "rtr": "Consent and right to represent confirmed",
    "must_have": "Must-have skills covered",
    "open": "Requirement still open",
}
_RTR_METHODS = {
    RtrMethod.EMAIL: "by email",
    RtrMethod.PHONE: "by phone",
    RtrMethod.TEXT: "by text",
    RtrMethod.SIGNED_DOCUMENT: "signed RTR",
    RtrMethod.OTHER: "recorded",
}


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    status: Status
    detail: str

    @property
    def label(self) -> str:
        return LABELS[self.name]

    @property
    def key(self) -> str:
        """What an override accepts: this check failing for this reason."""
        return f"{self.name}: {self.detail}"

    def as_json(self) -> dict[str, str]:
        return {
            "name": self.name,
            "label": self.label,
            "status": self.status,
            "detail": self.detail,
        }


def _status(passed: bool | None) -> Status:
    return "unknown" if passed is None else "passed" if passed else "failed"


def base_resume(db: Session, candidate_id: uuid.UUID) -> CandidateResume | None:
    """The candidate's latest parsed resume: what tailoring and these checks read."""
    return db.scalar(
        select(CandidateResume)
        .where(
            CandidateResume.candidate_id == candidate_id,
            CandidateResume.status == ResumeStatus.PARSED,
        )
        .order_by(CandidateResume.version.desc().nulls_last(), CandidateResume.created_at.desc())
        .limit(1)
    )


def rtr_of(db: Session, candidate_id: uuid.UUID, job_id: uuid.UUID) -> RtrConfirmation | None:
    return db.scalar(
        select(RtrConfirmation).where(
            RtrConfirmation.candidate_id == candidate_id, RtrConfirmation.job_id == job_id
        )
    )


def _duplicate(db: Session, candidate: Candidate, job: JobOrder) -> CheckResult:
    try:
        from app.modules.submissions.duplicates import find_duplicate
    except ImportError:  # BS5 not installed: nothing has been submitted through StaffPilot.
        return CheckResult("duplicate", "unknown", "Submissions aren't tracked yet")
    end_client = getattr(job, "end_client", None)
    previous = find_duplicate(
        db,
        candidate_id=candidate.id,
        end_client=end_client,
        job_id=job.id,
        within_days=DUPLICATE_WINDOW_DAYS,
    )
    if previous is None:
        target = end_client or "this role"
        return CheckResult("duplicate", "passed", f"Not submitted to {target} before")
    when = previous.applied_at.strftime("%b %d, %Y") if previous.applied_at else "earlier"
    to = previous.end_client or "this role"
    return CheckResult("duplicate", "failed", f"Already submitted to {to} on {when}")


def _resume_fresh(resume: CandidateResume | None, now: datetime) -> CheckResult:
    if resume is None:
        return CheckResult("resume_fresh", "failed", "No parsed resume on file")
    age = max(0, (now - resume.created_at).days)
    uploaded = "today" if age == 0 else "1 day ago" if age == 1 else f"{age} days ago"
    if age > RESUME_MAX_AGE_DAYS:
        return CheckResult(
            "resume_fresh",
            "failed",
            f"Uploaded {uploaded}; ask for an update (limit {RESUME_MAX_AGE_DAYS} days)",
        )
    return CheckResult("resume_fresh", "passed", f"Uploaded {uploaded}")


def _rtr(rtr: RtrConfirmation | None, confirmed_by: str | None) -> CheckResult:
    if rtr is None:
        return CheckResult("rtr", "failed", "Not confirmed: record the consultant's consent first")
    who = f" by {confirmed_by}" if confirmed_by else ""
    how = _RTR_METHODS.get(rtr.method, "recorded")
    return CheckResult("rtr", "passed", f"Confirmed {how}{who} on {rtr.confirmed_at:%b %d}")


def _must_have(candidate: Candidate, job: JobOrder, resume: CandidateResume | None) -> CheckResult:
    required = list(job.must_have_skills or [])
    if not required:
        return CheckResult("must_have", "passed", "The requirement lists no must-have skills")
    shown = CandidateSkills(candidate.skills, resume.raw_text if resume else None)
    missing = [skill for skill in required if not shown.evidence(skill)]
    if missing:
        return CheckResult("must_have", "failed", f"Not shown: {', '.join(missing)}")
    return CheckResult("must_have", "passed", f"All {len(required)} shown on the resume")


def run_checks(
    db: Session,
    candidate: Candidate,
    job: JobOrder,
    *,
    resume: CandidateResume | None = None,
    now: datetime | None = None,
) -> list[CheckResult]:
    """Every check, in the order the panel shows them. Reads only; writes nothing."""
    now = now or datetime.now(UTC)
    resume = resume or base_resume(db, candidate.id)
    terms = fit.evaluate(
        ConsultantTerms.from_candidate(candidate), RequirementTerms.from_job(job), now=now
    )
    by_name = {check.name: CheckResult(check.name, _status(check.passed), check.reason)
               for check in terms.checks}  # fmt: skip
    rtr = rtr_of(db, candidate.id, job.id)
    confirmed_by = db.get(User, rtr.confirmed_by_user_id) if rtr else None
    return [
        by_name["visa"],
        by_name["tax_terms"],
        by_name["rate"],
        by_name["location"],
        _duplicate(db, candidate, job),
        _resume_fresh(resume, now),
        _rtr(rtr, confirmed_by.name if confirmed_by else None),
        _must_have(candidate, job, resume),
        by_name["open"],
    ]
