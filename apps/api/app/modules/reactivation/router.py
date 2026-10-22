import uuid

from fastapi import APIRouter

from app.core.tenancy import Tenant
from app.modules.auth.access import recruitment_only
from app.modules.reactivation import public, service
from app.modules.reactivation.schemas import (
    AvailabilityIn,
    AvailabilityOut,
    CampaignDetail,
    CampaignIn,
    CampaignOut,
    PreviewItem,
    SendIn,
)

router = APIRouter(tags=["reactivation"])


@router.get("/reactivation/campaigns", dependencies=[recruitment_only])
def list_campaigns(tenant: Tenant) -> list[CampaignOut]:
    return service.list_campaigns(tenant)


@router.post("/reactivation/campaigns", dependencies=[recruitment_only], status_code=201)
def create_campaign(data: CampaignIn, tenant: Tenant) -> CampaignOut:
    return CampaignOut.model_validate(service.create(tenant, data))


@router.get("/reactivation/campaigns/{campaign_id}", dependencies=[recruitment_only])
def get_campaign(campaign_id: uuid.UUID, tenant: Tenant) -> CampaignDetail:
    return service.detail(tenant, campaign_id)


@router.get("/reactivation/campaigns/{campaign_id}/preview", dependencies=[recruitment_only])
def preview_campaign(campaign_id: uuid.UUID, tenant: Tenant) -> list[PreviewItem]:
    return service.preview(tenant, campaign_id)


@router.post("/reactivation/campaigns/{campaign_id}/send", dependencies=[recruitment_only])
def send_campaign(campaign_id: uuid.UUID, data: SendIn, tenant: Tenant) -> dict[str, int]:
    return {"queued": service.send(tenant, campaign_id, data.candidate_ids)}


@router.post("/reactivation/campaigns/{campaign_id}/close", dependencies=[recruitment_only])
def close_campaign(campaign_id: uuid.UUID, tenant: Tenant) -> CampaignOut:
    return CampaignOut.model_validate(service.close(tenant, campaign_id))


@router.get("/availability/{token}", tags=["public"])
def view_availability(token: str) -> AvailabilityOut:
    return public.view(token)


@router.post("/availability/{token}", tags=["public"])
def answer_availability(token: str, data: AvailabilityIn) -> AvailabilityOut:
    return public.answer(token, data)
