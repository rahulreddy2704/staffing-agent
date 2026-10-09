import hmac
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.tenancy import Tenant, TenantAdmin
from app.modules.auth.access import recruitment_only
from app.modules.integrations.inbound_sms import parse_inbound, parse_status, valid_signature
from app.modules.outreach import batches, inbound, inbox, sending, service
from app.modules.outreach.models import Channel
from app.modules.outreach.schemas import (
    ContactIn,
    ContactPlanOut,
    DevSmsIn,
    DraftIn,
    DraftOut,
    JobOutreachOut,
    LabelIn,
    MessageOut,
    PersonRef,
    PlanCounts,
    PlanEntryOut,
    PreviewIn,
    PreviewOut,
    ReplyIn,
    SendIn,
    SettingsIn,
    SettingsOut,
    TemplateIn,
    TemplateOut,
    TemplateUpdateIn,
    ThreadDetailOut,
    ThreadListOut,
    ThreadOut,
    UnsubscribeOut,
)

router = APIRouter(tags=["outreach"])
EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'


@router.get("/outreach/templates", dependencies=[recruitment_only])
def list_templates(tenant: Tenant, channel: Channel | None = None) -> list[TemplateOut]:
    return service.list_templates(tenant, channel)


@router.post("/outreach/templates", dependencies=[recruitment_only], status_code=201)
def create_template(data: TemplateIn, tenant: TenantAdmin) -> TemplateOut:
    return TemplateOut.model_validate(service.create_template(tenant, data))


@router.patch("/outreach/templates/{template_id}", dependencies=[recruitment_only])
def update_template(
    template_id: uuid.UUID, data: TemplateUpdateIn, tenant: TenantAdmin
) -> TemplateOut:
    return TemplateOut.model_validate(service.update_template(tenant, template_id, data))


@router.delete(
    "/outreach/templates/{template_id}", dependencies=[recruitment_only], status_code=204
)
def archive_template(template_id: uuid.UUID, tenant: TenantAdmin) -> None:
    service.archive_template(tenant, template_id)


@router.post("/outreach/templates/preview", dependencies=[recruitment_only])
def preview_template(data: PreviewIn, tenant: Tenant) -> PreviewOut:
    return service.preview(tenant, data)


@router.get("/outreach/settings", dependencies=[recruitment_only])
def get_outreach_settings(tenant: Tenant) -> SettingsOut:
    return service.settings_view(tenant)


@router.patch("/outreach/settings", dependencies=[recruitment_only])
def update_outreach_settings(data: SettingsIn, tenant: TenantAdmin) -> SettingsOut:
    return service.update_settings(tenant, data)


@router.post("/jobs/{job_id}/outreach", dependencies=[recruitment_only])
def contact_matches(job_id: uuid.UUID, data: ContactIn, tenant: Tenant) -> ContactPlanOut:
    result = batches.contact_matches(
        tenant,
        job_id,
        mode=data.channel,
        top_n=data.top_n,
        match_ids=data.match_ids,
        templates={Channel.SMS: data.sms_template_id, Channel.EMAIL: data.email_template_id},
        personalize=data.personalize,
        dry_run=data.dry_run,
    )
    entries = [
        PlanEntryOut(
            match_id=e.match_id,
            candidate=PersonRef(id=e.candidate.id, full_name=e.candidate.full_name),
            channel=e.channel,
            block_reason=e.block,
            block_text=sending.BLOCK_TEXT[e.block] if e.block else None,
            send_after=e.send_after,
        )
        for e in result.entries
    ]
    ready = [e for e in entries if e.channel is not None]
    counts = PlanCounts(
        sms=sum(e.channel is Channel.SMS for e in ready),
        email=sum(e.channel is Channel.EMAIL for e in ready),
        scheduled=sum(e.send_after is not None for e in ready),
        skipped=len(entries) - len(ready),
    )
    batch_id = result.batch.id if result.batch else None
    return ContactPlanOut(batch_id=batch_id, counts=counts, entries=entries)


@router.get("/jobs/{job_id}/outreach", dependencies=[recruitment_only])
def job_outreach(job_id: uuid.UUID, tenant: Tenant) -> JobOutreachOut:
    return JobOutreachOut(items=inbox.job_outreach(tenant, job_id))


@router.post("/matches/{match_id}/outreach/draft", dependencies=[recruitment_only])
def draft_message(match_id: uuid.UUID, data: DraftIn, tenant: Tenant) -> DraftOut:
    draft = sending.draft_for_match(
        tenant,
        match_id,
        channel=data.channel,
        template_id=data.template_id,
        personalize=data.personalize,
    )
    return DraftOut(subject=draft.subject, body=draft.body, personalized=draft.personalized)


@router.post("/matches/{match_id}/outreach", dependencies=[recruitment_only], status_code=201)
def send_message(match_id: uuid.UUID, data: SendIn, tenant: Tenant) -> MessageOut:
    message = sending.send_to_match(
        tenant,
        match_id,
        channel=data.channel,
        template_id=data.template_id,
        subject=data.subject,
        body=data.body,
        personalize=data.personalize,
    )
    return MessageOut.model_validate(message)


@router.get("/inbox/threads", dependencies=[recruitment_only])
def list_threads(
    tenant: Tenant,
    view: Annotated[str, Query(pattern="^(all|needs_reply|interested|unread|unknown)$")] = "all",
    channel: Channel | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> ThreadListOut:
    return inbox.list_threads(tenant, view=view, channel=channel, limit=limit, offset=offset)


@router.get("/inbox/threads/{thread_id}", dependencies=[recruitment_only])
def get_thread(thread_id: uuid.UUID, tenant: Tenant) -> ThreadDetailOut:
    return inbox.thread_detail(tenant, thread_id)


@router.post("/inbox/threads/{thread_id}/read", dependencies=[recruitment_only], status_code=204)
def mark_read(thread_id: uuid.UUID, tenant: Tenant) -> None:
    inbox.mark_read(tenant, thread_id)


@router.post(
    "/inbox/threads/{thread_id}/messages", dependencies=[recruitment_only], status_code=201
)
def reply(thread_id: uuid.UUID, data: ReplyIn, tenant: Tenant) -> MessageOut:
    return MessageOut.model_validate(
        sending.reply(tenant, thread_id, subject=data.subject, body=data.body)
    )


@router.patch("/outreach/messages/{message_id}", dependencies=[recruitment_only])
def set_label(message_id: uuid.UUID, data: LabelIn, tenant: Tenant) -> MessageOut:
    return MessageOut.model_validate(inbox.set_label(tenant, message_id, data.label))


@router.get("/candidates/{candidate_id}/threads", dependencies=[recruitment_only])
def candidate_threads(candidate_id: uuid.UUID, tenant: Tenant) -> list[ThreadOut]:
    return inbox.candidate_threads(tenant, candidate_id)


@router.post("/outreach/dev/inbound-sms", dependencies=[recruitment_only], status_code=204)
def simulate_sms(data: DevSmsIn, tenant: Tenant) -> None:
    service.simulate_sms(tenant, data.from_number, data.body)


def _check_sms_webhook(secret: str) -> None:
    configured = get_settings().inbound_sms_secret
    if configured is None or not hmac.compare_digest(
        secret.encode(), configured.get_secret_value().encode()
    ):
        raise NotFoundError("Not found.")


async def _twilio_form(request: Request) -> dict[str, str]:
    """The form fields, after checking Twilio's signature (when Twilio is the backend)."""
    form = await request.form(max_files=0, max_fields=100)
    params = [(name, str(value)) for name, value in form.multi_items()]
    await form.close()
    settings = get_settings()
    if settings.sms_backend == "twilio" and settings.twilio_auth_token is not None:
        url = settings.api_public_url + request.url.path
        if request.url.query:
            url += f"?{request.url.query}"
        token = settings.twilio_auth_token.get_secret_value()
        if not valid_signature(url, params, request.headers.get("X-Twilio-Signature"), token):
            raise NotFoundError("Not found.")
    return dict(params)


@router.post("/inbound/sms/{secret}", tags=["inbound"])
async def inbound_sms(secret: str, request: Request) -> Response:
    """Twilio incoming-text webhook (public; checked by path secret and signature). The empty
    TwiML reply means Twilio sends nothing back itself."""
    _check_sms_webhook(secret)
    sms = parse_inbound(await _twilio_form(request))
    if sms is not None:
        await run_in_threadpool(inbound.receive_sms, sms)
    return Response(EMPTY_TWIML, media_type="text/xml")


@router.post("/inbound/sms-status/{secret}", tags=["inbound"], status_code=204)
async def inbound_sms_status(secret: str, request: Request) -> None:
    _check_sms_webhook(secret)
    update = parse_status(await _twilio_form(request))
    if update is not None:
        await run_in_threadpool(inbound.receive_sms_status, update)


@router.get("/unsubscribe/{token}", tags=["inbound"])
def unsubscribe_status(token: str) -> UnsubscribeOut:
    agency_name, address, done = inbound.unsubscribe_status(token)
    return UnsubscribeOut(agency_name=agency_name, address=address, unsubscribed=done)


@router.post("/unsubscribe/{token}", tags=["inbound"])
def unsubscribe(token: str) -> UnsubscribeOut:
    """The unsubscribe page's button, and mail clients' one-click List-Unsubscribe POST."""
    inbound.unsubscribe(token)
    agency_name, address, done = inbound.unsubscribe_status(token)
    return UnsubscribeOut(agency_name=agency_name, address=address, unsubscribed=done)
