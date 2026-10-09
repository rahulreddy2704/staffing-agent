import uuid
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Query, Response

from app.core.tenancy import Tenant
from app.modules.auth.access import (
    in_job_scope,
    in_tailored_scope,
    in_verification_scope,
)
from app.modules.preparation import service
from app.modules.preparation.schemas import (
    OverrideIn,
    PreparationOut,
    RtrIn,
    RtrOut,
    TailoredResumeOut,
    TailoredResumeUpdateIn,
    VerificationOut,
)

router = APIRouter(tags=["preparation"])

PAIR = "/jobs/{job_id}/candidates/{candidate_id}"


def _preparation(tenant: Tenant, prep: service.Preparation) -> PreparationOut:
    people = service.people(tenant.db, prep.tailored, prep.verification, prep.rtr)
    return PreparationOut.build(prep, people)


def _tailored(tenant: Tenant, tailored: object) -> TailoredResumeOut:
    return TailoredResumeOut.build(tailored, service.people(tenant.db, tailored))


@router.get(f"{PAIR}/preparation", dependencies=[in_job_scope])
def get_preparation(job_id: uuid.UUID, candidate_id: uuid.UUID, tenant: Tenant) -> PreparationOut:
    return _preparation(tenant, service.get_preparation(tenant, job_id, candidate_id))


@router.post(f"{PAIR}/preparation", dependencies=[in_job_scope])
def open_preparation(job_id: uuid.UUID, candidate_id: uuid.UUID, tenant: Tenant) -> PreparationOut:
    return _preparation(tenant, service.open_preparation(tenant, job_id, candidate_id))


@router.post(f"{PAIR}/tailored-resumes", dependencies=[in_job_scope], status_code=202)
def request_tailoring(
    job_id: uuid.UUID, candidate_id: uuid.UUID, tenant: Tenant
) -> TailoredResumeOut:
    return _tailored(tenant, service.request_tailoring(tenant, job_id, candidate_id))


@router.get("/tailored-resumes/{tailored_id}", dependencies=[in_tailored_scope])
def get_tailored(tailored_id: uuid.UUID, tenant: Tenant) -> TailoredResumeOut:
    return _tailored(tenant, service.get_tailored(tenant, tailored_id))


@router.patch("/tailored-resumes/{tailored_id}", dependencies=[in_tailored_scope])
def update_tailored(
    tailored_id: uuid.UUID, data: TailoredResumeUpdateIn, tenant: Tenant
) -> TailoredResumeOut:
    tailored = service.update_tailored(
        tenant,
        tailored_id,
        summary=data.summary,
        skills=data.skills,
        bullets={b.id: b.text for b in data.bullets} if data.bullets is not None else None,
        hidden=data.hidden,
    )
    return _tailored(tenant, tailored)


@router.post("/tailored-resumes/{tailored_id}/approve", dependencies=[in_tailored_scope])
def approve_tailored(tailored_id: uuid.UUID, tenant: Tenant) -> TailoredResumeOut:
    return _tailored(tenant, service.approve_tailored(tenant, tailored_id))


@router.get(
    "/tailored-resumes/{tailored_id}/download",
    dependencies=[in_tailored_scope],
    response_class=Response,
)
def download_tailored(
    tailored_id: uuid.UUID,
    tenant: Tenant,
    format: Annotated[Literal["docx", "pdf"], Query()] = "docx",
) -> Response:
    file = service.download(tenant, tailored_id, format)
    disposition = f"attachment; filename*=UTF-8''{quote(file.filename)}"
    return Response(
        content=file.data,
        media_type=file.content_type,
        headers={"Content-Disposition": disposition, "Cache-Control": "no-store"},
    )


@router.post(f"{PAIR}/verifications", dependencies=[in_job_scope], status_code=201)
def verify(job_id: uuid.UUID, candidate_id: uuid.UUID, tenant: Tenant) -> VerificationOut:
    verification = service.verify(tenant, job_id, candidate_id)
    return VerificationOut.build(verification, service.people(tenant.db, verification))


@router.post("/verifications/{verification_id}/override", dependencies=[in_verification_scope])
def override(verification_id: uuid.UUID, data: OverrideIn, tenant: Tenant) -> VerificationOut:
    verification = service.override(tenant, verification_id, data.reason)
    return VerificationOut.build(verification, service.people(tenant.db, verification))


@router.put(f"{PAIR}/rtr", dependencies=[in_job_scope])
def confirm_rtr(job_id: uuid.UUID, candidate_id: uuid.UUID, data: RtrIn, tenant: Tenant) -> RtrOut:
    rtr = service.confirm_rtr(tenant, job_id, candidate_id, method=data.method, note=data.note)
    return RtrOut.build(rtr, service.people(tenant.db, rtr))


@router.delete(f"{PAIR}/rtr", dependencies=[in_job_scope], status_code=204)
def withdraw_rtr(job_id: uuid.UUID, candidate_id: uuid.UUID, tenant: Tenant) -> Response:
    service.withdraw_rtr(tenant, job_id, candidate_id)
    return Response(status_code=204)
