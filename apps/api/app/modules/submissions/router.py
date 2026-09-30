import uuid
from urllib.parse import quote

from fastapi import APIRouter, Response
from sqlalchemy.orm import Session

from app.core.tenancy import Tenant
from app.modules.submissions import prepared, sending, service
from app.modules.submissions.models import Submission
from app.modules.submissions.schemas import (
    AppliedIn,
    ApplyIn,
    ApplyOut,
    ApplyResumeOut,
    ApplyTargetOut,
    EmailDraftOut,
    EmailSendIn,
    ReadinessOut,
    StatusIn,
    SubmissionEmailOut,
    SubmissionListOut,
    SubmissionOut,
    WithdrawIn,
)

router = APIRouter(tags=["submissions"])


def _out(db: Session, submissions: list[Submission]) -> list[SubmissionOut]:
    emails = service.latest_emails(db, [s.id for s in submissions])
    return [
        SubmissionOut.model_validate(s).model_copy(
            update={
                "email": SubmissionEmailOut.model_validate(emails[s.id]) if s.id in emails else None
            }
        )
        for s in submissions
    ]


def _one(db: Session, submission: Submission) -> SubmissionOut:
    return _out(db, [submission])[0]


def file_response(resume: prepared.ResumeFile) -> Response:
    ascii_name = resume.filename.encode("ascii", "replace").decode().replace('"', "'")
    return Response(
        content=resume.data,
        media_type=resume.content_type,
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(resume.filename)}"
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/jobs/{job_id}/candidates/{candidate_id}/apply")
def apply(job_id: uuid.UUID, candidate_id: uuid.UUID, data: ApplyIn, tenant: Tenant) -> ApplyOut:
    result = service.apply(tenant, job_id, candidate_id, data)
    submission = result.submission
    return ApplyOut(
        submission=_one(tenant.db, submission),
        target=ApplyTargetOut(
            method=result.target.method,
            url=result.target.url,
            site=result.target.site,
            label=result.target.label,
        ),
        resume=ApplyResumeOut(
            kind=result.resume.kind,
            filename=result.resume.filename,
            download_url=f"/api/v1/submissions/{submission.id}/resume",
        )
        if result.resume
        else None,
        email_draft=EmailDraftOut(
            to=result.email_draft.to,
            subject=result.email_draft.subject,
            body=result.email_draft.body,
            from_email=result.from_email,
        )
        if result.email_draft
        else None,
        readiness=ReadinessOut(status=result.readiness.status, blocking=result.readiness.blocking)
        if result.readiness
        else None,
    )


@router.get("/jobs/{job_id}/submissions")
def list_job_submissions(job_id: uuid.UUID, tenant: Tenant) -> SubmissionListOut:
    items = service.list_for_job(tenant.db, job_id)
    return SubmissionListOut(items=_out(tenant.db, items), total=len(items))


@router.get("/candidates/{candidate_id}/submissions")
def list_candidate_submissions(candidate_id: uuid.UUID, tenant: Tenant) -> SubmissionListOut:
    items = service.list_for_candidate(tenant.db, candidate_id)
    return SubmissionListOut(items=_out(tenant.db, items), total=len(items))


@router.get("/submissions/{submission_id}")
def get_submission(submission_id: uuid.UUID, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, service.get(tenant.db, submission_id))


@router.get(
    "/submissions/{submission_id}/resume",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}, prepared.DOCX: {}}}},
)
def download_resume(submission_id: uuid.UUID, tenant: Tenant) -> Response:
    return file_response(service.resume_for(tenant.db, submission_id))


@router.post("/submissions/{submission_id}/applied")
def confirm_applied(submission_id: uuid.UUID, data: AppliedIn, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, service.confirm_applied(tenant, submission_id, data.note))


@router.post("/submissions/{submission_id}/withdraw")
def withdraw(submission_id: uuid.UUID, data: WithdrawIn, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, service.withdraw(tenant, submission_id, data.reason))


@router.post("/submissions/{submission_id}/status")
def change_status(submission_id: uuid.UUID, data: StatusIn, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, service.change_status(tenant, submission_id, data.status, data.note))


@router.post("/submissions/{submission_id}/email", status_code=202)
def send_email(submission_id: uuid.UUID, data: EmailSendIn, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, sending.queue_email(tenant, submission_id, data))
