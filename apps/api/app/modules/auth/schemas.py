import unicodedata
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.core.security import Role
from app.modules.auth.models import InviteStatus

_BIDI_CONTROLS = set("‪‫‬‭‮⁦⁧⁨⁩")


def _printable(value: str) -> str:
    """Names end up in email subjects and logs: no control or text-direction characters."""
    if any(unicodedata.category(char) == "Cc" or char in _BIDI_CONTROLS for char in value):
        raise ValueError("must not contain control characters")
    return value


Email = Annotated[EmailStr, AfterValidator(lambda value: value.strip().lower())]
Password = Annotated[str, StringConstraints(min_length=10, max_length=128)]
PersonName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(_printable),
]
AgencyName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=200),
    AfterValidator(_printable),
]
InviteToken = Annotated[str, StringConstraints(min_length=20, max_length=200)]


class SignupIn(BaseModel):
    agency_name: AgencyName
    name: PersonName
    email: Email
    password: Password
    # Required when the server sets SIGNUP_CODE (invite-only signup).
    signup_code: str | None = Field(default=None, max_length=200)


class LoginIn(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=128)
    # The 6-digit code, when the account has two-step sign-in on.
    otp: str | None = Field(default=None, min_length=6, max_length=6, pattern=r"^\d{6}$")


class MfaSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class MfaCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class MfaDisableIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    role: Role
    is_active: bool
    last_login_at: datetime | None
    mfa_enabled: bool
    created_at: datetime


class AgencyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    plan: str
    bench_sales_enabled: bool
    recruitment_enabled: bool
    created_at: datetime


class SessionOut(BaseModel):
    """Returned on signup, login and invite accept. The session token itself is only in the
    httpOnly `sp_session` cookie, so page scripts never see it; API clients read the cookie
    and may send it back as `Authorization: Bearer <token>`."""

    expires_at: datetime
    user: UserOut
    agency: AgencyOut


class MeOut(BaseModel):
    user: UserOut
    agency: AgencyOut


class UpdateMeIn(BaseModel):
    name: PersonName


class AgencySettingsIn(BaseModel):
    """Only the settings sent are changed."""

    model_config = ConfigDict(extra="forbid")

    bench_sales_enabled: bool | None = None
    recruitment_enabled: bool | None = None


class UserListOut(BaseModel):
    items: list[UserOut]


class InviteCreateIn(BaseModel):
    email: Email
    role: Literal["admin", "recruiter", "bench_sales"]


class InviterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class InviteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    role: Role
    status: InviteStatus
    invited_by: InviterOut | None
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class InviteCreatedOut(InviteOut):
    # The link goes to the invitee by email. It's returned to the inviter only when email isn't
    # really sent (EMAIL_BACKEND=console, development): otherwise an admin could accept an
    # invite for someone else's address and hold that email's only StaffPilot account.
    invite_url: str | None
    resent: bool


class InviteListOut(BaseModel):
    items: list[InviteOut]


class InviteTokenIn(BaseModel):
    token: InviteToken


class InvitePreviewOut(BaseModel):
    email: str
    role: Role
    agency_name: str
    expires_at: datetime


class InviteAcceptIn(BaseModel):
    token: InviteToken
    name: PersonName
    password: Password


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: Password


class PasswordResetCreatedOut(BaseModel):
    # Shown to the owner or admin to pass on; never emailed.
    reset_url: str
    expires_at: datetime


class PasswordResetPreviewOut(BaseModel):
    email: str
    agency_name: str
    expires_at: datetime


class PasswordResetIn(BaseModel):
    token: InviteToken
    password: Password


class SystemStatusOut(BaseModel):
    """What's configured on the server, as yes/no only (owners and admins)."""

    ai_key: bool
    embeddings_key: bool
    email_backend_real: bool
    sms_backend_real: bool
    storage_s3: bool
    signup_code_set: bool
    virus_scan: bool
