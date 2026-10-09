import uuid

from fastapi import APIRouter

from app.core.tenancy import Tenant, TenantAdmin
from app.modules.auth.access import recruitment_only
from app.modules.prescreen import chat, service
from app.modules.prescreen.schemas import (
    AnswerIn,
    PrescreenDetailOut,
    PrescreenOut,
    PrescreenSettingsIn,
    PrescreenSettingsOut,
    PublicScreenOut,
    PublicTurnOut,
)

router = APIRouter(tags=["prescreen"])


def _public(view: chat.PublicView) -> PublicScreenOut:
    return PublicScreenOut(
        agency_name=view.agency_name,
        job_title=view.job_title,
        status=view.status,
        turns=[PublicTurnOut(role=role, body=body) for role, body in view.turns],
        options=view.options,
        answered=view.answered,
        total=view.total,
        expires_at=view.expires_at,
    )


@router.get("/screens/{token}", tags=["public"])
def get_screen(token: str) -> PublicScreenOut:
    """The candidate's chat (public; the 128-bit token is the key)."""
    return _public(chat.view(token))


@router.post("/screens/{token}/answers", tags=["public"])
def answer_screen(token: str, data: AnswerIn) -> PublicScreenOut:
    return _public(chat.answer(token, data.text))


@router.get("/jobs/{job_id}/prescreens", dependencies=[recruitment_only])
def list_job_prescreens(job_id: uuid.UUID, tenant: Tenant) -> list[PrescreenOut]:
    return service.list_for_job(tenant, job_id)


@router.get("/prescreens/{prescreen_id}", dependencies=[recruitment_only])
def get_prescreen(prescreen_id: uuid.UUID, tenant: Tenant) -> PrescreenDetailOut:
    return service.detail(tenant, prescreen_id)


@router.get("/prescreen/settings", dependencies=[recruitment_only])
def get_prescreen_settings(tenant: Tenant) -> PrescreenSettingsOut:
    return service.settings_view(tenant)


@router.patch("/prescreen/settings", dependencies=[recruitment_only])
def update_prescreen_settings(
    data: PrescreenSettingsIn, tenant: TenantAdmin
) -> PrescreenSettingsOut:
    return service.update_settings(tenant, data)
