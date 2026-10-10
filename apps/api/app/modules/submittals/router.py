import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response, status

from app.core.tenancy import Tenant, TenantAdmin, TenantContext
from app.modules.auth.access import recruitment_only
from app.modules.auth.models import User
from app.modules.auth.schemas import InviterOut
from app.modules.clients.models import Client
from app.modules.mailboxes.service import get_mailbox
from app.modules.submissions import service as submissions
from app.modules.submissions.models import ResumeKind, Submission
from app.modules.submissions.prepared import ResumeFile
from app.modules.submissions.router import file_response
from app.modules.submissions.schemas import SubmissionEmailOut
from app.modules.submittals import client_email, service
from app.modules.submittals.export import render
from app.modules.submittals.models import SubmittalPack
from app.modules.submittals.schemas import (
    ApproveIn,
    ClientStatusIn,
    EmailDraftOut,
    QueueFilter,
    RejectIn,
    SubmittalCandidateOut,
    SubmittalClientOut,
    SubmittalDetailOut,
    SubmittalEditIn,
    SubmittalIn,
    SubmittalJobOut,
    SubmittalListOut,
    SubmittalOut,
    SubmittalSettingsIn,
    SubmittalSettingsOut,
)

router = APIRouter(tags=["submittals"])


def _person(tenant: TenantContext, user_id: uuid.UUID | None) -> InviterOut | None:
    user = tenant.db.get(User, user_id) if user_id else None
    return InviterOut.model_validate(user) if user else None


def _out(tenant: TenantContext, items: list[Submission]) -> list[SubmittalOut]:
    db = tenant.db
    packs = service.packs_for(db, [s.id for s in items])
    emails = submissions.latest_emails(db, [s.id for s in items])
    result = []
    for submission in items:
        pack: SubmittalPack = packs[submission.id]
        job = submission.job
        client = db.get(Client, job.client_id) if job.client_id else None
        email = emails.get(submission.id)
        result.append(
            SubmittalOut(
                id=submission.id,
                status=submission.status,
                client_status=service.client_status(submission.status),
                candidate=SubmittalCandidateOut(
                    id=submission.candidate.id,
                    full_name=submission.candidate.full_name,
                    title=submission.candidate.title,
                ),
                job=SubmittalJobOut(
                    id=job.id,
                    title=job.title,
                    received_at=job.received_at,
                    owner_user_id=job.owner_user_id,
                ),
                client=SubmittalClientOut(id=client.id, name=client.name) if client else None,
                end_client=submission.end_client,
                rate_submitted=submission.rate_submitted,
                rate_unit=submission.rate_unit,
                created_by=_person(tenant, pack.created_by_user_id),
                created_at=pack.created_at,
                status_changed_at=submission.status_changed_at,
                sent_at=submission.applied_at,
                time_to_submit_seconds=submission.time_to_submit_seconds,
                approved_at=pack.approved_at,
                approved_by=_person(tenant, pack.approved_by_user_id),
                delivery=pack.delivery,
                decision_note=pack.decision_note,
                mode=pack.mode,
                warning=pack.warning,
                generation_ms=pack.generation_ms,
                generated_at=pack.generated_at,
                version=pack.version,
                resume_source=pack.resume_source,
                writeup=pack.writeup,
                blocked=pack.blocked,
                email=SubmissionEmailOut.model_validate(email) if email else None,
                can_approve=service.can_approve(tenant, job),
                duplicate_window_days=submission.duplicate_window_days,
            )
        )
    return result


def _detail(tenant: TenantContext, submission: Submission) -> SubmittalDetailOut:
    (out,) = _out(tenant, [submission])
    draft = None
    if out.status == "pending_approval":
        client = tenant.db.get(Client, out.client.id) if out.client else None
        made = client_email.draft(
            submission.candidate,
            submission.job,
            out.writeup,
            submissions.email_sender(tenant.db, tenant),
            client.contacts if client else [],
        )
        mailbox = get_mailbox(tenant.db, tenant.user_id)
        draft = EmailDraftOut(
            to=made.to,
            subject=made.subject,
            body=made.body,
            from_email=mailbox.from_email if mailbox else None,
        )
    return SubmittalDetailOut(**out.model_dump(), email_draft=draft)


@router.post(
    "/jobs/{job_id}/candidates/{candidate_id}/submittal",
    dependencies=[recruitment_only],
    status_code=status.HTTP_201_CREATED,
)
def create_submittal(
    job_id: uuid.UUID,
    candidate_id: uuid.UUID,
    data: SubmittalIn,
    tenant: Tenant,
    response: Response,
) -> SubmittalDetailOut:
    """Build the pack (201); it waits in the approval queue. One already waiting comes back
    unchanged (200) unless `remake` is set."""
    submission, built = service.create(tenant, job_id, candidate_id, data)
    if not built:
        response.status_code = status.HTTP_200_OK
    return _detail(tenant, submission)


@router.get("/submittals/settings", dependencies=[recruitment_only])
def get_submittal_settings(tenant: Tenant) -> SubmittalSettingsOut:
    return SubmittalSettingsOut(**service.settings_view(tenant).model_dump())


@router.patch("/submittals/settings", dependencies=[recruitment_only])
def update_submittal_settings(
    data: SubmittalSettingsIn, tenant: TenantAdmin
) -> SubmittalSettingsOut:
    settings = service.update_settings(tenant, data.duplicate_window_days)
    return SubmittalSettingsOut(**settings.model_dump())


@router.get("/submittals", dependencies=[recruitment_only])
def list_submittals(
    tenant: Tenant,
    which: Annotated[QueueFilter, Query(alias="status")] = "pending",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SubmittalListOut:
    items, total, pending = service.list_queue(tenant, which, limit, offset)
    return SubmittalListOut(items=_out(tenant, items), total=total, pending=pending)


@router.get("/submittals/{submission_id}", dependencies=[recruitment_only])
def get_submittal(submission_id: uuid.UUID, tenant: Tenant) -> SubmittalDetailOut:
    submission, _ = service.get(tenant.db, submission_id)
    return _detail(tenant, submission)


@router.patch("/submittals/{submission_id}", dependencies=[recruitment_only])
def edit_submittal(
    submission_id: uuid.UUID, data: SubmittalEditIn, tenant: Tenant
) -> SubmittalDetailOut:
    return _detail(tenant, service.edit(tenant, submission_id, data))


@router.post("/submittals/{submission_id}/approve", dependencies=[recruitment_only])
def approve_submittal(
    submission_id: uuid.UUID, data: ApproveIn, tenant: Tenant
) -> SubmittalDetailOut:
    """Email it to the client (queued, sent from your mailbox) or mark it sent for a download."""
    return _detail(tenant, service.approve(tenant, submission_id, data))


@router.post("/submittals/{submission_id}/reject", dependencies=[recruitment_only])
def reject_submittal(
    submission_id: uuid.UUID, data: RejectIn, tenant: Tenant
) -> SubmittalDetailOut:
    return _detail(tenant, service.reject(tenant, submission_id, data.reason))


@router.post("/submittals/{submission_id}/status", dependencies=[recruitment_only])
def move_submittal(
    submission_id: uuid.UUID, data: ClientStatusIn, tenant: Tenant
) -> SubmittalDetailOut:
    return _detail(
        tenant, service.move(tenant, submission_id, data.status, data.note, data.placement)
    )


@router.get("/submittals/{submission_id}/resume", dependencies=[recruitment_only])
def download_submittal_resume(
    submission_id: uuid.UUID,
    tenant: Tenant,
    fmt: Annotated[Literal["docx", "pdf"], Query(alias="format")] = "pdf",
) -> Response:
    """The client-ready resume (agency template, no contact details), for preview or upload."""
    submission, pack = service.get(tenant.db, submission_id)
    rendered = render(tenant.db, submission, pack, fmt)
    return file_response(
        ResumeFile(ResumeKind.SUBMITTAL, rendered.filename, rendered.content_type, rendered.data)
    )
