from fastapi import APIRouter, Response

from app.core.tenancy import Tenant
from app.modules.mailboxes import service
from app.modules.mailboxes.schemas import MailboxIn, MailboxOut, MailboxStatusOut

router = APIRouter(tags=["mailbox"])


@router.get("/me/mailbox")
def get_mailbox(tenant: Tenant) -> MailboxStatusOut:
    mailbox = service.get_mailbox(tenant.db, tenant.user_id)
    return MailboxStatusOut(mailbox=MailboxOut.model_validate(mailbox) if mailbox else None)


@router.put("/me/mailbox")
def save_mailbox(data: MailboxIn, tenant: Tenant) -> MailboxOut:
    return MailboxOut.model_validate(service.save_mailbox(tenant, data))


@router.post("/me/mailbox/test")
def verify_mailbox(tenant: Tenant) -> MailboxOut:
    return MailboxOut.model_validate(service.verify_mailbox(tenant))


@router.delete("/me/mailbox", status_code=204)
def delete_mailbox(tenant: Tenant) -> Response:
    service.delete_mailbox(tenant)
    return Response(status_code=204)
