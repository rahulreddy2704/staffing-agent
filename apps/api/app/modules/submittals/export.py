"""The pack's resume as DOCX or PDF, in BS4's agency template (export.py).

The presenter in the footer is whoever approved the pack (before approval, whoever made it):
the client contacts the agency, never the candidate.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.modules.auth.models import Agency, User
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.preparation.export import (
    CONTENT_TYPES,
    Format,
    Presenter,
    RenderedFile,
    filename,
    render_docx,
    render_pdf,
)
from app.modules.submissions.models import Submission
from app.modules.submittals.models import SubmittalPack


def pack_of(db: Session, submission_id: uuid.UUID) -> SubmittalPack | None:
    return db.scalar(select(SubmittalPack).where(SubmittalPack.submission_id == submission_id))


def render(db: Session, submission: Submission, pack: SubmittalPack, fmt: Format) -> RenderedFile:
    if fmt not in CONTENT_TYPES:
        raise ValueError(f"unknown format {fmt!r}")
    agency = db.get(Agency, pack.agency_id)
    user_id = pack.approved_by_user_id or pack.created_by_user_id
    user = db.get(User, user_id) if user_id else None
    presenter = Presenter(
        agency=agency.name if agency else "",
        name=user.name if user else None,
        email=user.email if user else None,
    )
    candidate = db.get(Candidate, submission.candidate_id)
    job = db.get(JobOrder, submission.job_id)
    renderer = render_docx if fmt == "docx" else render_pdf
    return RenderedFile(
        filename=filename(
            candidate.full_name if candidate else "Resume", job.title if job else None, fmt
        ),
        content_type=CONTENT_TYPES[fmt],
        data=renderer(pack.resume_content, presenter),
    )


def approved_resume(db: Session, submission_id: uuid.UUID) -> RenderedFile:
    """The PDF that goes to the client (BS5's send task attaches it)."""
    submission = db.get(Submission, submission_id)
    pack = pack_of(db, submission_id)
    if submission is None or pack is None:
        raise NotFoundError("Submittal not found.")
    if pack.approved_at is None:
        raise ConflictError("This submittal isn't approved.")
    return render(db, submission, pack, "pdf")
