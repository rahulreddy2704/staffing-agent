"""Two sides of the Chrome extension (BS5).

- /me/extension-tokens: the portal's settings page (a signed-in session) makes and revokes the
  tokens the extension signs in with.
- /extension/*: the extension itself, signed in with one of those tokens (auth.py).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.core.tenancy import Tenant
from app.modules.auth.models import Agency, User
from app.modules.extension import service
from app.modules.extension.auth import ExtensionTenant
from app.modules.extension.schemas import (
    AppliedOut,
    ExtensionAgencyOut,
    ExtensionMeOut,
    ExtensionTokenCreatedOut,
    ExtensionTokenIn,
    ExtensionTokenListOut,
    ExtensionTokenOut,
    ExtensionUserOut,
    FillCandidateOut,
    FillJobOut,
    FillRateOut,
    FillResumeOut,
    PreparedListOut,
    PreparedSubmissionOut,
)
from app.modules.submissions.router import file_response

router = APIRouter(tags=["extension"])


@router.get("/me/extension-tokens")
def list_tokens(tenant: Tenant) -> ExtensionTokenListOut:
    return ExtensionTokenListOut(
        items=[ExtensionTokenOut.model_validate(t) for t in service.list_tokens(tenant)]
    )


@router.post("/me/extension-tokens", status_code=201)
def create_token(data: ExtensionTokenIn, tenant: Tenant) -> ExtensionTokenCreatedOut:
    token, raw = service.create_token(tenant, data.label)
    fields = ExtensionTokenOut.model_validate(token).model_dump()
    return ExtensionTokenCreatedOut(**fields, token=raw)


@router.delete("/me/extension-tokens/{token_id}", status_code=204)
def revoke_token(token_id: uuid.UUID, tenant: Tenant) -> Response:
    service.revoke_token(tenant, token_id)
    return Response(status_code=204)


@router.get("/extension/me")
def extension_me(tenant: ExtensionTenant) -> ExtensionMeOut:
    user = tenant.db.get(User, tenant.user_id)
    agency = tenant.db.get(Agency, tenant.agency_id)
    assert user is not None and agency is not None
    return ExtensionMeOut(
        user=ExtensionUserOut(id=user.id, name=user.name, email=user.email),
        agency=ExtensionAgencyOut(id=agency.id, name=agency.name),
    )


def _prepared_out(item: service.Prepared) -> PreparedSubmissionOut:
    submission, candidate = item.submission, item.submission.candidate
    first, _, last = candidate.full_name.partition(" ")
    resume = item.resume
    return PreparedSubmissionOut(
        id=submission.id,
        status=submission.status,
        method=submission.method,
        posting_url=submission.posting_url,
        matches_page=item.matches_page,
        job=FillJobOut(id=submission.job.id, title=submission.job.title),
        end_client=submission.end_client,
        candidate=FillCandidateOut(
            id=candidate.id,
            full_name=candidate.full_name,
            first_name=first,
            last_name=last.strip(),
            email=candidate.email,
            phone=candidate.phone,
            city=candidate.city,
            state=candidate.state,
            country=candidate.country,
            linkedin_url=candidate.linkedin_url,
            title=candidate.title,
            years_experience=candidate.years_experience,
            work_authorization=service.visa_label(candidate),
            requires_sponsorship=service.requires_sponsorship(candidate),
            availability=candidate.availability,
        ),
        rate=FillRateOut(amount=submission.rate_submitted, unit=submission.rate_unit)
        if submission.rate_submitted is not None and submission.rate_unit is not None
        else None,
        resume=FillResumeOut(
            filename=resume.filename or f"{candidate.full_name} - {submission.job.title}.docx",
            content_type=resume.content_type,
            kind=resume.kind,
        )
        if resume
        else None,
    )


@router.get("/extension/submissions")
def prepared_submissions(
    tenant: ExtensionTenant, url: Annotated[str | None, Query(max_length=2000)] = None
) -> PreparedListOut:
    return PreparedListOut(
        items=[_prepared_out(item) for item in service.prepared_submissions(tenant, url)]
    )


@router.get("/extension/submissions/{submission_id}/resume", response_class=Response)
def prepared_resume(submission_id: uuid.UUID, tenant: ExtensionTenant) -> Response:
    return file_response(service.resume_file(tenant, submission_id))


@router.post("/extension/submissions/{submission_id}/applied")
def mark_applied(submission_id: uuid.UUID, tenant: ExtensionTenant) -> AppliedOut:
    submission = service.mark_applied(tenant, submission_id)
    return AppliedOut(id=submission.id, status=submission.status, applied_at=submission.applied_at)
