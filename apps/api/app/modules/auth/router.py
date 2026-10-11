import uuid

from fastapi import APIRouter, Response

from app.core.config import get_settings
from app.core.tenancy import Tenant, TenantAdmin
from app.modules.auth import service
from app.modules.auth.schemas import (
    AgencyOut,
    AgencySettingsIn,
    InviteAcceptIn,
    InviteCreatedOut,
    InviteCreateIn,
    InviteListOut,
    InviteOut,
    InvitePreviewOut,
    InviteTokenIn,
    LoginIn,
    MeOut,
    SessionOut,
    SignupIn,
    UpdateMeIn,
    UserListOut,
    UserOut,
)

router = APIRouter()


def _session_response(session: service.AuthSession, response: Response) -> SessionOut:
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=session.token,
        max_age=settings.access_token_ttl_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return SessionOut(
        expires_at=session.expires_at,
        user=UserOut.model_validate(session.user),
        agency=AgencyOut.model_validate(session.agency),
    )


@router.post("/auth/signup", status_code=201, tags=["auth"])
def signup(data: SignupIn, response: Response) -> SessionOut:
    return _session_response(service.signup(data), response)


@router.post("/auth/login", tags=["auth"])
def login(data: LoginIn, response: Response) -> SessionOut:
    return _session_response(service.login(data), response)


@router.post("/auth/logout", status_code=204, response_class=Response, tags=["auth"])
def logout() -> Response:
    settings = get_settings()
    response = Response(status_code=204)
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/auth/me", tags=["auth"])
def me(tenant: Tenant) -> MeOut:
    user, agency = service.get_me(tenant)
    return MeOut(user=UserOut.model_validate(user), agency=AgencyOut.model_validate(agency))


@router.patch("/auth/me", tags=["auth"])
def update_me(data: UpdateMeIn, tenant: Tenant) -> UserOut:
    return UserOut.model_validate(service.update_me(tenant, data))


@router.patch("/agency/settings", tags=["agency"])
def update_agency_settings(data: AgencySettingsIn, tenant: TenantAdmin) -> AgencyOut:
    return AgencyOut.model_validate(service.update_agency_settings(tenant, data))


@router.get("/users", tags=["team"])
def list_users(tenant: Tenant) -> UserListOut:
    return UserListOut(items=[UserOut.model_validate(u) for u in service.list_users(tenant)])


@router.get("/invites", tags=["team"])
def list_invites(tenant: TenantAdmin) -> InviteListOut:
    return InviteListOut(
        items=[InviteOut.model_validate(invite) for invite in service.list_invites(tenant)]
    )


@router.post("/invites", status_code=201, tags=["team"])
def create_invite(data: InviteCreateIn, tenant: TenantAdmin) -> InviteCreatedOut:
    invite, url, resent = service.create_invite(tenant, data)
    return InviteCreatedOut(
        **InviteOut.model_validate(invite).model_dump(), invite_url=url, resent=resent
    )


@router.post("/invites/{invite_id}/revoke", tags=["team"])
def revoke_invite(invite_id: uuid.UUID, tenant: TenantAdmin) -> InviteOut:
    return InviteOut.model_validate(service.revoke_invite(tenant, invite_id))


@router.post("/invites/preview", tags=["team"])
def preview_invite(data: InviteTokenIn) -> InvitePreviewOut:
    invite, agency_name = service.preview_invite(data.token)
    return InvitePreviewOut(
        email=invite.email, role=invite.role, agency_name=agency_name, expires_at=invite.expires_at
    )


@router.post("/invites/accept", status_code=201, tags=["team"])
def accept_invite(data: InviteAcceptIn, response: Response) -> SessionOut:
    return _session_response(service.accept_invite(data), response)


@router.post("/users/{user_id}/deactivate", tags=["team"])
def deactivate_user(user_id: uuid.UUID, tenant: TenantAdmin) -> UserOut:
    return UserOut.model_validate(service.deactivate_user(tenant, user_id))


@router.post("/users/{user_id}/reactivate", tags=["team"])
def reactivate_user(user_id: uuid.UUID, tenant: TenantAdmin) -> UserOut:
    return UserOut.model_validate(service.reactivate_user(tenant, user_id))
