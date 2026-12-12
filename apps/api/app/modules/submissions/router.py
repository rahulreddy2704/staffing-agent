import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Query, Response
from sqlalchemy.orm import Session

from app.core.csv_export import csv_response
from app.core.tenancy import Tenant
from app.modules.auth.access import in_job_scope, in_submission_scope, recruiting_allowed
from app.modules.submissions import board, prepared, sending, service, trust
from app.modules.submissions.models import Submission, SubmissionStatus
from app.modules.submissions.schemas import (
    AppliedIn,
    ApplyIn,
    ApplyOut,
    ApplyResumeOut,
    ApplyTargetOut,
    BoardItemOut,
    BoardOut,
    EmailDraftOut,
    EmailSendIn,
    FollowUpIn,
    ReadinessOut,
    StatusIn,
    SubmissionEmailOut,
    SubmissionListOut,
    SubmissionOut,
    TrustOut,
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


@router.post("/jobs/{job_id}/candidates/{candidate_id}/apply", dependencies=[in_job_scope])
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


@router.get("/jobs/{job_id}/submissions", dependencies=[in_job_scope])
def list_job_submissions(job_id: uuid.UUID, tenant: Tenant) -> SubmissionListOut:
    items = service.list_for_job(tenant.db, job_id)
    return SubmissionListOut(items=_out(tenant.db, items), total=len(items))


@router.get("/candidates/{candidate_id}/submissions")
def list_candidate_submissions(candidate_id: uuid.UUID, tenant: Tenant) -> SubmissionListOut:
    items = service.list_for_candidate(
        tenant.db, candidate_id, requirements_only=not recruiting_allowed(tenant)
    )
    return SubmissionListOut(items=_out(tenant.db, items), total=len(items))


def _filters(
    tenant: Tenant,
    status: list[SubmissionStatus],
    recruiter: str | None,
    candidate_id: uuid.UUID | None,
    vendor_id: uuid.UUID | None,
    q: str | None,
    follow_up: bool,
) -> board.BoardFilters:
    return board.BoardFilters(
        statuses=status,
        recruiter=recruiter,
        candidate_id=candidate_id,
        vendor_id=vendor_id,
        q=q,
        follow_up=follow_up,
        requirements_only=not recruiting_allowed(tenant),
    )


Statuses = Annotated[list[SubmissionStatus], Query(max_length=7)]
Recruiter = Annotated[str | None, Query(max_length=40)]
Search = Annotated[str | None, Query(max_length=200)]


@router.get("/submissions")
def list_board(
    tenant: Tenant,
    status: Statuses = [],  # noqa: B006
    recruiter: Recruiter = None,
    candidate_id: uuid.UUID | None = None,
    vendor_id: uuid.UUID | None = None,
    q: Search = None,
    follow_up: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> BoardOut:
    filters = _filters(tenant, status, recruiter, candidate_id, vendor_id, q, follow_up)
    result = board.board(tenant, filters, limit=limit, offset=offset)
    items = [
        BoardItemOut.model_validate(
            out.model_dump()
            | {
                "vendor": submission.vendor,
                "follow_up_due": board.is_follow_up_due(submission, result.now),
            }
        )
        for out, submission in zip(_out(tenant.db, result.items), result.items, strict=True)
    ]
    return BoardOut(
        items=items,
        total=result.total,
        counts=result.counts,
        follow_ups_due=result.follow_ups_due,
    )


@router.get("/submissions/export.csv", response_class=Response)
def export_board(
    tenant: Tenant,
    status: Statuses = [],  # noqa: B006
    recruiter: Recruiter = None,
    candidate_id: uuid.UUID | None = None,
    vendor_id: uuid.UUID | None = None,
    q: Search = None,
    follow_up: bool = False,
) -> Response:
    filters = _filters(tenant, status, recruiter, candidate_id, vendor_id, q, follow_up)
    return csv_response(board.export_csv(tenant, filters), "submissions.csv")


@router.get("/submissions/{submission_id}", dependencies=[in_submission_scope])
def get_submission(submission_id: uuid.UUID, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, service.get(tenant.db, submission_id))


@router.get("/submissions/{submission_id}/trust", dependencies=[in_submission_scope])
def submission_trust(submission_id: uuid.UUID, tenant: Tenant) -> TrustOut:
    return trust.build(tenant.db, service.get(tenant.db, submission_id))


@router.get(
    "/submissions/{submission_id}/resume",
    dependencies=[in_submission_scope],
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}, prepared.DOCX: {}}}},
)
def download_resume(submission_id: uuid.UUID, tenant: Tenant) -> Response:
    return file_response(service.resume_for(tenant.db, submission_id))


@router.post("/submissions/{submission_id}/applied", dependencies=[in_submission_scope])
def confirm_applied(submission_id: uuid.UUID, data: AppliedIn, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, service.confirm_applied(tenant, submission_id, data.note))


@router.post("/submissions/{submission_id}/withdraw", dependencies=[in_submission_scope])
def withdraw(submission_id: uuid.UUID, data: WithdrawIn, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, service.withdraw(tenant, submission_id, data.reason))


@router.post("/submissions/{submission_id}/status", dependencies=[in_submission_scope])
def change_status(submission_id: uuid.UUID, data: StatusIn, tenant: Tenant) -> SubmissionOut:
    return _one(
        tenant.db,
        service.change_status(tenant, submission_id, data.status, data.note, data.placement),
    )


@router.post("/submissions/{submission_id}/follow-up", dependencies=[in_submission_scope])
def follow_up(submission_id: uuid.UUID, data: FollowUpIn, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, board.follow_up(tenant, submission_id, data.note))


@router.post(
    "/submissions/{submission_id}/email", dependencies=[in_submission_scope], status_code=202
)
def send_email(submission_id: uuid.UUID, data: EmailSendIn, tenant: Tenant) -> SubmissionOut:
    return _one(tenant.db, sending.queue_email(tenant, submission_id, data))
