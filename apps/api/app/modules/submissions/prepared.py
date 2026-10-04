"""BS4's side of applying: the verification result and the resume to send.

BS4 (modules/preparation) is built alongside BS5. It's imported lazily here and nowhere else in
BS5, so applying works before BS4 is merged: readiness() returns None ("BS4 hasn't checked
this") and resume_file() falls back to the consultant's own latest resume, unchanged.
"""

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.candidates.models import CandidateResume, ResumeStatus
from app.modules.integrations.file_storage import StoredFileNotFound, get_file_storage
from app.modules.submissions.models import ResumeKind

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ReadinessStatus = Literal["passed", "overridden", "failed", "not_verified"]
# What applying accepts: every check passed, or the recruiter overrode the failures (logged).
APPLY_OK = frozenset({"passed", "overridden"})


@dataclass(frozen=True, slots=True)
class Readiness:
    status: ReadinessStatus
    # Why applying is blocked, one line per failed check.
    blocking: list[str]
    # The approved tailored resume, if there is one.
    tailored_resume_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class ResumeFile:
    kind: ResumeKind
    filename: str
    content_type: str
    data: bytes


def readiness(db: Session, *, candidate_id: uuid.UUID, job_id: uuid.UUID) -> Readiness | None:
    """BS4's verification of this consultant for this requirement; None without BS4."""
    try:
        from app.modules.preparation.readiness import apply_readiness
    except ImportError:
        return None
    result = apply_readiness(db, candidate_id=candidate_id, job_id=job_id)
    return Readiness(
        status=result.status,
        blocking=[str(reason) for reason in result.blocking],
        tailored_resume_id=result.tailored_resume_id,
    )


def base_resume(db: Session, candidate_id: uuid.UUID) -> CandidateResume | None:
    """The consultant's latest parsed resume."""
    return db.scalar(
        select(CandidateResume)
        .where(
            CandidateResume.candidate_id == candidate_id,
            CandidateResume.status == ResumeStatus.PARSED,
        )
        .order_by(CandidateResume.version.desc().nulls_last(), CandidateResume.created_at.desc())
        .limit(1)
    )


def _tailored_file(db: Session, tailored_resume_id: uuid.UUID) -> ResumeFile | None:
    try:
        from app.modules.preparation.export import render_tailored_resume
    except ImportError:
        return None
    # Word: vendors reformat resumes onto their own template. Raises if not approved.
    rendered = render_tailored_resume(db, tailored_resume_id, "docx")
    return ResumeFile(ResumeKind.TAILORED, rendered.filename, rendered.content_type, rendered.data)


def resume_file(
    db: Session, *, candidate_id: uuid.UUID, tailored_resume_id: uuid.UUID | None
) -> ResumeFile:
    """The file to send: the approved tailored resume, else the consultant's own resume."""
    if tailored_resume_id is not None:
        tailored = _tailored_file(db, tailored_resume_id)
        if tailored is not None:
            return tailored
    resume = base_resume(db, candidate_id)
    if resume is None:
        raise NotFoundError("This consultant has no resume on file. Upload one first.")
    try:
        data = get_file_storage().get(resume.file_key)
    except StoredFileNotFound:
        raise NotFoundError("The resume file is missing. Upload it again.") from None
    return ResumeFile(ResumeKind.BASE, resume.filename, resume.content_type, data)


@dataclass(frozen=True, slots=True)
class ResumeInfo:
    kind: ResumeKind
    # The consultant's own file name; BS4 names a tailored resume when it renders it.
    filename: str | None
    content_type: str


def resume_summary(
    db: Session, *, candidate_id: uuid.UUID, tailored_resume_id: uuid.UUID | None
) -> ResumeInfo | None:
    """Which file resume_file() would send, without reading it. None when there's none."""
    if tailored_resume_id is not None and _tailored_available():
        return ResumeInfo(ResumeKind.TAILORED, None, DOCX)
    resume = base_resume(db, candidate_id)
    if resume is None:
        return None
    return ResumeInfo(ResumeKind.BASE, resume.filename, resume.content_type)


def _tailored_available() -> bool:
    try:
        from app.modules.preparation.export import render_tailored_resume  # noqa: F401
    except ImportError:
        return False
    return True


def submittal_file(db: Session, submission_id: uuid.UUID) -> ResumeFile:
    """C6's approved client-ready resume (PDF) for a submittal. Imported lazily, like BS4:
    submittals builds on this module. Raises if the pack is missing or not approved."""
    from app.modules.submittals.export import approved_resume

    rendered = approved_resume(db, submission_id)
    return ResumeFile(ResumeKind.SUBMITTAL, rendered.filename, rendered.content_type, rendered.data)
