import uuid

from fastapi import APIRouter, Depends, Response

from app.core.config import get_settings
from app.core.limits import limit_per_ip
from app.core.tenancy import Tenant, TenantAdmin
from app.modules.auth import accounts, service
from app.modules.auth.schemas import (
    AgencyOut,
    AgencySettingsIn,
    ChangePasswordIn,
    InviteAcceptIn,
    InviteCreatedOut,
    InviteCreateIn,
    InviteListOut,
    InviteOut,
    InvitePreviewOut,
    InviteTokenIn,
    LoginIn,
    MeOut,
    PasswordResetCreatedOut,
    PasswordResetIn,
    PasswordResetPreviewOut,
    SessionOut,
    SignupIn,
    SystemStatusOut,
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


@router.post(
    "/auth/signup",
    status_code=201,
    tags=["auth"],
    dependencies=[Depends(limit_per_ip("signup"))],
)
def signup(data: SignupIn, response: Response) -> SessionOut:
    return _session_response(service.signup(data), response)


@router.post("/auth/login", tags=["auth"], dependencies=[Depends(limit_per_ip("login"))])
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


@router.post("/auth/change-password", status_code=204, response_class=Response, tags=["auth"])
def change_password(data: ChangePasswordIn, tenant: Tenant) -> Response:
    accounts.change_password(tenant, data)
    return Response(status_code=204)


@router.patch("/agency/settings", tags=["agency"])
def update_agency_settings(data: AgencySettingsIn, tenant: TenantAdmin) -> AgencyOut:
    return AgencyOut.model_validate(service.update_agency_settings(tenant, data))


@router.get("/users", tags=["team"])
def list_users(tenant: Tenant) -> UserListOut:
    return UserListOut(items=[UserOut.model_validate(u) for u in service.list_users(tenant)])


@router.post("/users/{user_id}/deactivate", tags=["team"])
def deactivate_user(user_id: uuid.UUID, tenant: TenantAdmin) -> UserOut:
    return UserOut.model_validate(accounts.set_active(tenant, user_id, active=False))


@router.post("/users/{user_id}/reactivate", tags=["team"])
def reactivate_user(user_id: uuid.UUID, tenant: TenantAdmin) -> UserOut:
    return UserOut.model_validate(accounts.set_active(tenant, user_id, active=True))


@router.post("/users/{user_id}/password-reset", status_code=201, tags=["team"])
def create_password_reset(user_id: uuid.UUID, tenant: TenantAdmin) -> PasswordResetCreatedOut:
    url, expires_at = accounts.create_password_reset(tenant, user_id)
    return PasswordResetCreatedOut(reset_url=url, expires_at=expires_at)


@router.post("/password-resets/preview", tags=["auth"])
def preview_password_reset(data: InviteTokenIn) -> PasswordResetPreviewOut:
    email, agency_name, expires_at = accounts.preview_password_reset(data.token)
    return PasswordResetPreviewOut(email=email, agency_name=agency_name, expires_at=expires_at)


@router.post("/password-resets/complete", status_code=204, response_class=Response, tags=["auth"])
def complete_password_reset(data: PasswordResetIn) -> Response:
    accounts.reset_password(data)
    return Response(status_code=204)


@router.get("/system/status", tags=["agency"])
def system_status(tenant: TenantAdmin) -> SystemStatusOut:
    settings = get_settings()
    return SystemStatusOut(
        ai_key=settings.anthropic_api_key is not None,
        embeddings_key=settings.voyage_api_key is not None,
        email_backend_real=settings.email_backend != "console",
        sms_backend_real=settings.sms_backend != "console",
        storage_s3=settings.storage_backend == "s3",
        signup_code_set=settings.signup_code is not None,
    )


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
