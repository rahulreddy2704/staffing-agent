"""Account upkeep: changing a password, deactivating teammates, admin-made reset links.

A deactivated user's session stops working on their next request: get_tenant() (and the
extension's token check) refuse inactive users.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import (
    AuthenticationError,
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
)
from app.core.security import (
    Role,
    create_access_token,
    derive_url_token,
    hash_password,
    hash_url_token,
    new_token_nonce,
    verify_password,
)
from app.core.tenancy import TenantContext, cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency, PasswordReset, User
from app.modules.auth.schemas import ChangePasswordIn, PasswordResetIn

RESET_TTL = timedelta(hours=24)
INVALID_RESET = "This reset link is invalid, used or expired. Ask your admin for a new one."


def _now() -> datetime:
    return datetime.now(UTC)


def end_sessions(db: Session, user: User, actor: Actor, reason: str) -> None:
    """Sign the user out everywhere: every token issued before now stops working."""
    user.session_version += 1
    log_activity(
        db,
        actor=actor,
        action="user.sessions_ended",
        entity_type="user",
        entity_id=user.id,
        metadata={"reason": reason},
    )


def change_password(tenant: TenantContext, data: ChangePasswordIn) -> tuple[str, datetime]:
    """Ends every other session, and returns a fresh token for this one so it stays signed in."""
    db = tenant.db
    user = db.scalar(select(User).where(User.id == tenant.user_id).with_for_update())
    if user is None:
        raise AuthenticationError("Your session has expired. Please sign in again.")
    if not verify_password(user.password_hash, data.current_password):
        raise DomainError("Your current password is incorrect.")
    user.password_hash = hash_password(data.new_password)
    log_activity(
        db,
        actor=tenant.actor,
        action="user.password_changed",
        entity_type="user",
        entity_id=user.id,
    )
    end_sessions(db, user, tenant.actor, "password_changed")
    db.commit()
    return create_access_token(user.id, user.agency_id, session_version=user.session_version)


def _teammate(tenant: TenantContext, user_id: uuid.UUID) -> User:
    """Another user of the agency that this owner or admin may manage (the router checks the
    role). Only owners manage owners, so an admin can't take over or lock out an owner."""
    if user_id == tenant.user_id:
        raise ConflictError("You can't do this to your own account.")
    user = tenant.db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise NotFoundError("User not found.")
    if user.role is Role.OWNER and tenant.role is not Role.OWNER:
        raise PermissionDeniedError("Only an owner can manage another owner.")
    return user


def set_active(tenant: TenantContext, user_id: uuid.UUID, active: bool) -> User:
    db = tenant.db
    owners: set[uuid.UUID] = set()
    if not active:
        # Locked first, in one order: two owners deactivating each other at once can't both
        # succeed and leave the agency without an owner.
        owners = set(
            db.scalars(
                select(User.id)
                .where(User.role == Role.OWNER, User.is_active.is_(True))
                .order_by(User.id)
                .with_for_update()
            )
        )
    user = _teammate(tenant, user_id)
    if user.is_active == active:
        return user
    if not active and user.role is Role.OWNER and not owners - {user.id}:
        raise ConflictError("The agency needs at least one active owner.")
    user.is_active = active
    log_activity(
        db,
        actor=tenant.actor,
        action="user.reactivated" if active else "user.deactivated",
        entity_type="user",
        entity_id=user.id,
        metadata={"role": user.role},
    )
    db.commit()
    return user


def _reset_url(reset: PasswordReset) -> str:
    token = derive_url_token("password_reset", str(reset.id), reset.token_nonce)
    reset.token_hash = hash_url_token(token)
    return f"{get_settings().web_app_url.rstrip('/')}/reset/{token}"


def create_password_reset(tenant: TenantContext, user_id: uuid.UUID) -> tuple[str, datetime]:
    """A 24-hour, single-use link for a teammate to set a new password. Making another
    replaces the open one. Returns (link, expiry); the link is never stored or emailed."""
    db = tenant.db
    user = _teammate(tenant, user_id)
    reset = db.scalar(
        select(PasswordReset)
        .where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
        .with_for_update()
    )
    if reset is None:
        reset = PasswordReset(id=uuid.uuid4(), user_id=user.id)
        db.add(reset)
    reset.token_nonce = new_token_nonce()
    url = _reset_url(reset)
    reset.expires_at = _now() + RESET_TTL
    reset.created_by_user_id = tenant.user_id
    log_activity(
        db,
        actor=tenant.actor,
        action="user.password_reset_created",
        entity_type="user",
        entity_id=user.id,
    )
    db.commit()
    return url, reset.expires_at


def _reset_ref(token: str) -> Row[Any]:
    """(reset_id, agency_id) behind a link, which arrives before the agency is known."""
    found = cross_tenant_lookup("lookup_password_reset", hash_url_token(token))
    if found is None:
        raise NotFoundError(INVALID_RESET)
    return found


def _open_reset(db: Session, ref: Row[Any], token: str) -> PasswordReset:
    reset = db.scalar(
        select(PasswordReset).where(PasswordReset.id == ref.reset_id).with_for_update()
    )
    if (
        reset is None
        or reset.used_at is not None
        or reset.expires_at <= _now()
        or reset.token_hash != hash_url_token(token)  # rotated since the lookup
    ):
        raise NotFoundError(INVALID_RESET)
    return reset


def preview_password_reset(token: str) -> tuple[str, str, datetime]:
    """(email, agency name, expiry) for the reset page."""
    ref = _reset_ref(token)
    with tenant_session(ref.agency_id) as db:
        reset = _open_reset(db, ref, token)
        user = db.get(User, reset.user_id)
        agency = db.get(Agency, ref.agency_id)
        if user is None or agency is None:
            raise NotFoundError(INVALID_RESET)
        return user.email, agency.name, reset.expires_at


def reset_password(data: PasswordResetIn) -> None:
    ref = _reset_ref(data.token)
    with tenant_session(ref.agency_id) as db:
        reset = _open_reset(db, ref, data.token)
        user = db.scalar(select(User).where(User.id == reset.user_id).with_for_update())
        if user is None:
            raise NotFoundError(INVALID_RESET)
        user.password_hash = hash_password(data.password)
        reset.used_at = _now()
        log_activity(
            db,
            actor=Actor.user(user.id),
            action="user.password_reset",
            entity_type="user",
            entity_id=user.id,
        )
        end_sessions(db, user, Actor.user(user.id), "password_reset")
        db.commit()
