import uuid

from fastapi import APIRouter

from app.core.tenancy import Tenant
from app.modules.confirmations import service
from app.modules.confirmations.schemas import (
    AnswersIn,
    ConfirmationListOut,
    ConfirmationOut,
    ConfirmIn,
    PublicConfirmationOut,
)

router = APIRouter(tags=["confirmations"])


@router.get("/requirements/{job_id}/confirmations")
def list_confirmations(job_id: uuid.UUID, tenant: Tenant) -> ConfirmationListOut:
    return service.list_for_job(tenant, job_id)


@router.post("/requirements/{job_id}/confirmations", status_code=201)
def start_confirmation(job_id: uuid.UUID, data: ConfirmIn, tenant: Tenant) -> ConfirmationOut:
    return service.start(tenant, job_id, data.candidate_id)


@router.patch("/confirmations/{confirmation_id}")
def update_confirmation(
    confirmation_id: uuid.UUID, data: AnswersIn, tenant: Tenant
) -> ConfirmationOut:
    return service.update_answers(tenant, confirmation_id, data)


@router.post("/confirmations/{confirmation_id}/sent")
def mark_sent(confirmation_id: uuid.UUID, tenant: Tenant) -> ConfirmationOut:
    return service.mark_sent(tenant, confirmation_id)


@router.get("/confirm/{token}", tags=["public"])
def view_confirmation(token: str) -> PublicConfirmationOut:
    return service.public_view(token)


@router.post("/confirm/{token}/answers", tags=["public"])
def answer_confirmation(token: str, data: AnswersIn) -> PublicConfirmationOut:
    return service.public_answer(token, data)
