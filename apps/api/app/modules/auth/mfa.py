"""Two-step sign-in with an authenticator app (TOTP). No HTTP here: the router calls these.

Setup stores an encrypted secret that does nothing until a valid code proves the app has it.
Once enabled, password sign-in also needs a current code, and a code's time step can be used
only once. Disabling needs the password and a current code.
"""

from datetime import UTC, datetime

from sqlalchemy import select

from app.core import totp
from app.core.errors import AuthenticationError, ConflictError, DomainError
from app.core.secrets import decrypt_secret, encrypt_secret
from app.core.security import verify_password
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.auth.models import User

ISSUER = "StaffPilot"
MFA_REQUIRED = "Enter the 6-digit code from your authenticator app to finish signing in."
INVALID_CODE = "That code isn't right. Check your authenticator app and try again."


def _me(tenant: TenantContext) -> User:
    user = tenant.db.scalar(select(User).where(User.id == tenant.user_id).with_for_update())
    if user is None:
        raise AuthenticationError("Your session has expired. Please sign in again.")
    return user


def _secret(user: User) -> str:
    if user.mfa_secret is None:
        raise DomainError("Start the two-step sign-in setup first.")
    return decrypt_secret(user.mfa_secret)


def setup(tenant: TenantContext) -> tuple[str, str]:
    """(secret, otpauth link) for the authenticator app. Nothing is enforced until enable()."""
    user = _me(tenant)
    if user.mfa_enabled:
        raise ConflictError("Two-step sign-in is already on.")
    secret = totp.new_secret()
    user.mfa_secret = encrypt_secret(secret)
    user.mfa_last_step = None
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="user.mfa_setup_started",
        entity_type="user",
        entity_id=user.id,
    )
    tenant.db.commit()
    return secret, totp.otpauth_uri(secret, user.email, ISSUER)


def enable(tenant: TenantContext, code: str) -> None:
    user = _me(tenant)
    if user.mfa_enabled:
        raise ConflictError("Two-step sign-in is already on.")
    step = totp.verify(_secret(user), code)
    if step is None:
        raise DomainError(INVALID_CODE)
    user.mfa_enabled_at = datetime.now(UTC)
    user.mfa_last_step = step
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="user.mfa_enabled",
        entity_type="user",
        entity_id=user.id,
    )
    tenant.db.commit()


def disable(tenant: TenantContext, password: str, code: str) -> None:
    user = _me(tenant)
    if not verify_password(user.password_hash, password):
        raise DomainError("Your password is incorrect.")
    if not user.mfa_enabled:
        raise DomainError("Two-step sign-in isn't on.")
    if totp.verify(_secret(user), code) is None:
        raise DomainError(INVALID_CODE)
    user.mfa_enabled_at = None
    user.mfa_secret = None
    user.mfa_last_step = None
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="user.mfa_disabled",
        entity_type="user",
        entity_id=user.id,
    )
    tenant.db.commit()


def require_code(user: User, code: str | None) -> None:
    """Sign-in check for an account with two-step on. Raises unless `code` is a current code
    that hasn't been used before. The caller's commit saves the new last-used step."""
    if not code:
        raise AuthenticationError(MFA_REQUIRED)
    step = totp.verify(_secret(user), code)
    if step is None or (user.mfa_last_step is not None and step <= user.mfa_last_step):
        raise AuthenticationError(INVALID_CODE)
    user.mfa_last_step = step
