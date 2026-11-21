"""Accounts: agency signup, login, profile, the team list and invites. No HTTP here."""

import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Row, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.alerts import security_alert
from app.core.config import get_settings
from app.core.db import run_after_commit
from app.core.errors import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    TooManyRequestsError,
)
from app.core.limits import auth_limiter
from app.core.security import (
    InvalidAccessToken,
    Role,
    burn_password_check,
    create_access_token,
    decode_access_token,
    hash_password,
    hash_url_token,
    new_token_nonce,
    password_needs_rehash,
    verify_password,
)
from app.core.tenancy import TenantContext, cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.events.models import Activity
from app.modules.auth import mfa
from app.modules.auth.accounts import end_sessions
from app.modules.auth.emails import invite_token, invite_url
from app.modules.auth.models import Agency, Invite, InviteStatus, User
from app.modules.auth.schemas import (
    AgencySettingsIn,
    InviteAcceptIn,
    InviteCreateIn,
    LoginIn,
    SignupIn,
    UpdateMeIn,
)
from app.modules.auth.tasks import send_invite_email
from app.modules.billing import service as billing_service

logger = logging.getLogger(__name__)

INVALID_LOGIN = "Invalid email or password."
INVALID_INVITE = "This invite link is invalid or has expired."
LOGIN_ATTEMPTS_PER_EMAIL_PER_MINUTE = 10
# Same text whether or not the email has an account, so signup can't be used to find members.
SIGNUP_UNAVAILABLE = "Couldn't create that account. If you already have one, sign in instead."


@dataclass(frozen=True, slots=True)
class AuthSession:
    token: str
    expires_at: datetime
    user: User
    agency: Agency


def _now() -> datetime:
    return datetime.now(UTC)


def _violated_constraint(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def _start_session(user: User, agency: Agency) -> AuthSession:
    token, expires_at = create_access_token(
        user.id, agency.id, session_version=user.session_version
    )
    return AuthSession(token=token, expires_at=expires_at, user=user, agency=agency)


def sign_out(token: str | None) -> None:
    """Logout: end every session of the user behind this token. A missing or already-invalid
    token has nothing to end, so logout still succeeds for it."""
    if not token:
        return
    try:
        claims = decode_access_token(token)
    except InvalidAccessToken:
        return
    with tenant_session(claims.agency_id) as db:
        user = db.get(User, claims.user_id)
        if user is None or user.session_version != claims.session_version:
            return
        end_sessions(db, user, Actor.user(user.id), "logout")
        db.commit()


def _commit_new_account(db: Session, email_taken_message: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _violated_constraint(exc) == "uq_users_email":
            raise ConflictError(email_taken_message) from None
        raise


def find_login(email: str) -> Row[Any] | None:
    """(user_id, agency_id, password_hash, is_active) for an email, whichever agency it's in."""
    return cross_tenant_lookup("lookup_login", email)


def _check_signup_code(given: str | None) -> None:
    expected = get_settings().signup_code
    if expected is None:
        return
    if not hmac.compare_digest((given or "").encode(), expected.get_secret_value().encode()):
        raise PermissionDeniedError("Signup is by invitation. Check your access code.")


def signup(data: SignupIn) -> AuthSession:
    """Create an agency and its owner. The new agency's id is the session's tenant."""
    _check_signup_code(data.signup_code)
    agency_id = uuid.uuid4()
    with tenant_session(agency_id) as db:
        agency = Agency(
            id=agency_id,
            name=data.agency_name,
            settings={"recruitment_enabled": get_settings().new_agency_recruitment_enabled},
        )
        db.add(agency)
        db.flush()  # the user and activities below reference the agency row
        user = User(
            id=uuid.uuid4(),
            email=data.email,
            name=data.name,
            password_hash=hash_password(data.password),
            role=Role.OWNER,
            last_login_at=_now(),
        )
        db.add(user)
        actor = Actor.user(user.id)
        log_activity(
            db,
            actor=actor,
            action="agency.created",
            entity_type="agency",
            entity_id=agency.id,
            metadata={"name": agency.name},
        )
        log_activity(
            db,
            actor=actor,
            action="user.created",
            entity_type="user",
            entity_id=user.id,
            metadata={"email": user.email, "role": user.role, "via": "signup"},
        )
        _commit_new_account(db, SIGNUP_UNAVAILABLE)
    return _start_session(user, agency)


def login(data: LoginIn) -> AuthSession:
    # Per-account throttle: per-IP limits alone let one account be guessed from many addresses.
    email_key = hashlib.sha256(data.email.encode()).hexdigest()
    if not auth_limiter.allow(("login-email", email_key), LOGIN_ATTEMPTS_PER_EMAIL_PER_MINUTE):
        security_alert(
            f"login-throttle:{email_key}",
            "Sign-in attempts blocked for one account",
            "More than the allowed sign-in attempts were made for one account in a minute, so the "
            "extra attempts were blocked. The account is identified by this hash, not the address: "
            f"{email_key[:16]}. Failed attempts are in the activity log as user.login_failed.",
        )
        raise TooManyRequestsError(
            "Too many attempts for this account. Wait a minute and try again."
        )
    found = find_login(data.email)
    if found is None:
        burn_password_check(data.password)
        fingerprint = hashlib.sha256(data.email.encode()).hexdigest()[:16]
        logger.warning("login failed for an unknown email (sha256 prefix %s)", fingerprint)
        raise AuthenticationError(INVALID_LOGIN)
    # Always check the password, so an inactive account takes as long to reject.
    password_ok = verify_password(found.password_hash, data.password)
    if not found.is_active or not password_ok:
        _record_failed_login(found, "inactive" if not found.is_active else "wrong_password")
        raise AuthenticationError(INVALID_LOGIN)

    with tenant_session(found.agency_id) as db:
        user = db.get(User, found.user_id)
        agency = db.get(Agency, found.agency_id)
        if user is None or agency is None:
            raise AuthenticationError(INVALID_LOGIN)
        if user.mfa_enabled:
            try:
                mfa.require_code(user, data.otp)
            except AuthenticationError:
                if data.otp:  # a wrong code is a failed attempt; a missing one just asks again
                    _record_failed_login(found, "mfa")
                raise
        user.last_login_at = _now()
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(data.password)
        log_activity(
            db,
            actor=Actor.user(user.id),
            action="user.logged_in",
            entity_type="user",
            entity_id=user.id,
        )
        db.commit()
    return _start_session(user, agency)


def _record_failed_login(found: Row[Any], reason: str) -> None:
    # The person trying isn't known to be the user, so the actor is the system.
    with tenant_session(found.agency_id) as db:
        log_activity(
            db,
            actor=Actor.system(),
            action="user.login_failed",
            entity_type="user",
            entity_id=found.user_id,
            metadata={"reason": reason},
        )
        db.commit()


def get_me(tenant: TenantContext) -> tuple[User, Agency]:
    user = tenant.db.get(User, tenant.user_id)
    agency = tenant.db.get(Agency, tenant.agency_id)
    if user is None or agency is None:
        raise AuthenticationError("Your session has expired. Please sign in again.")
    return user, agency


def update_me(tenant: TenantContext, data: UpdateMeIn) -> User:
    user, _ = get_me(tenant)
    if user.name != data.name:
        user.name = data.name
        log_activity(
            tenant.db,
            actor=tenant.actor,
            action="user.updated",
            entity_type="user",
            entity_id=user.id,
            metadata={"fields": ["name"]},
        )
        tenant.db.commit()
    return user


def update_agency_settings(tenant: TenantContext, data: AgencySettingsIn) -> Agency:
    """Owners and admins switch agency features on and off (the router checks the role)."""
    db = tenant.db
    agency = db.scalar(select(Agency).where(Agency.id == tenant.agency_id).with_for_update())
    if agency is None:
        raise AuthenticationError("Your session has expired. Please sign in again.")
    current = dict(agency.settings or {})
    changes = {
        name: value
        for name, value in data.model_dump(exclude_unset=True).items()
        if value is not None and current.get(name, True) != value
    }
    if not changes:
        return agency
    agency.settings = current | changes  # a new dict, so the JSON column is marked changed
    log_activity(
        db,
        actor=tenant.actor,
        action="agency.settings_updated",
        entity_type="agency",
        entity_id=agency.id,
        metadata=changes,
    )
    db.commit()
    return agency


def list_users(tenant: TenantContext) -> list[User]:
    return list(tenant.db.scalars(select(User).order_by(User.created_at, User.id)))


def list_invites(tenant: TenantContext) -> list[Invite]:
    stmt = (
        select(Invite)
        .options(selectinload(Invite.invited_by))
        .order_by(Invite.created_at.desc(), Invite.id.desc())
    )
    return list(tenant.db.scalars(stmt))


def _check_invite_limits(db: Session, open_invite: Invite | None, now: datetime) -> None:
    settings = get_settings()
    cooldown = timedelta(seconds=settings.invite_resend_cooldown_seconds)
    if open_invite is not None and open_invite.updated_at > now - cooldown:
        raise TooManyRequestsError(
            "An invite was just sent to this email. Wait a minute before resending."
        )
    sent_today = db.scalar(
        select(func.count())
        .select_from(Activity)
        .where(
            Activity.action.in_(("invite.created", "invite.resent")),
            Activity.occurred_at > now - timedelta(days=1),
        )
    )
    if (sent_today or 0) >= settings.invite_daily_limit:
        raise TooManyRequestsError("Your agency has reached today's invite limit.")


def create_invite(tenant: TenantContext, data: InviteCreateIn) -> tuple[Invite, str | None, bool]:
    """Invite a teammate by email. Returns (invite, link to show or None, whether it's a resend).

    Re-inviting an email with an open invite rotates its link, so the old one stops working.
    The link is shown to the inviter only when email isn't really sent (console backend).
    """
    db = tenant.db
    if db.scalar(select(User.id).where(User.email == data.email)) is not None:
        raise ConflictError("This person is already on your team.")

    # Check billing limits before creating an invite
    billing_service.ensure_seat_available(db, invite=True)

    now = _now()
    invite = db.scalar(
        select(Invite)
        .where(
            Invite.email == data.email,
            Invite.accepted_at.is_(None),
            Invite.revoked_at.is_(None),
        )
        .with_for_update()
    )
    _check_invite_limits(db, invite, now)
    resent = invite is not None
    if invite is None:
        invite = Invite(id=uuid.uuid4(), email=data.email)
        db.add(invite)
    invite.role = Role(data.role)
    invite.token_nonce = new_token_nonce()
    token = invite_token(invite.id, invite.token_nonce)
    invite.token_hash = hash_url_token(token)
    invite.expires_at = now + timedelta(days=get_settings().invite_ttl_days)
    invite.invited_by_user_id = tenant.user_id

    log_activity(
        db,
        actor=tenant.actor,
        action="invite.resent" if resent else "invite.created",
        entity_type="invite",
        entity_id=invite.id,
        metadata={"email": invite.email, "role": invite.role},
    )
    args = (str(tenant.agency_id), str(invite.id), invite.token_nonce)
    run_after_commit(db, lambda: send_invite_email.delay(*args))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _violated_constraint(exc) == "uq_invites_open_email":
            raise ConflictError("Someone just invited this email. Refresh and try again.") from None
        raise
    shown_url = invite_url(token) if get_settings().email_backend == "console" else None
    return invite, shown_url, resent


def revoke_invite(tenant: TenantContext, invite_id: uuid.UUID) -> Invite:
    db = tenant.db
    invite = db.scalar(select(Invite).where(Invite.id == invite_id).with_for_update())
    if invite is None:
        raise NotFoundError("Invite not found.")
    if invite.accepted_at is not None:
        raise ConflictError("This invite was already accepted.")
    if invite.revoked_at is None:
        invite.revoked_at = _now()
        log_activity(
            db,
            actor=tenant.actor,
            action="invite.revoked",
            entity_type="invite",
            entity_id=invite.id,
            metadata={"email": invite.email, "role": invite.role},
        )
        db.commit()
    return invite


def _invite_ref(token: str) -> Row[Any]:
    """(invite_id, agency_id) behind a link. Links arrive before the agency is known."""
    found = cross_tenant_lookup("lookup_invite", hash_url_token(token))
    if found is None:
        raise NotFoundError(INVALID_INVITE)
    return found


def preview_invite(token: str) -> tuple[Invite, str]:
    """The invite behind a link and its agency's name, for the accept page."""
    ref = _invite_ref(token)
    with tenant_session(ref.agency_id) as db:
        invite = db.get(Invite, ref.invite_id)
        agency = db.get(Agency, ref.agency_id)
        if invite is None or agency is None or invite.status is not InviteStatus.PENDING:
            raise NotFoundError(INVALID_INVITE)
        return invite, agency.name


def accept_invite(data: InviteAcceptIn) -> AuthSession:
    ref = _invite_ref(data.token)
    with tenant_session(ref.agency_id) as db:
        invite = db.scalar(select(Invite).where(Invite.id == ref.invite_id).with_for_update())
        if invite is None or invite.status is not InviteStatus.PENDING:
            raise NotFoundError(INVALID_INVITE)
        if invite.token_hash != hash_url_token(data.token):
            raise NotFoundError(INVALID_INVITE)
        agency = db.get(Agency, invite.agency_id)
        if agency is None:
            raise NotFoundError(INVALID_INVITE)

        # Check billing limits before accepting an invite
        billing_service.ensure_seat_available(db, invite=False)

        now = _now()
        user = User(
            id=uuid.uuid4(),
            email=invite.email,
            name=data.name,
            password_hash=hash_password(data.password),
            role=invite.role,
            last_login_at=now,
        )
        db.add(user)
        invite.accepted_at = now
        invite.accepted_user_id = user.id
        actor = Actor.user(user.id)
        log_activity(
            db,
            actor=actor,
            action="user.created",
            entity_type="user",
            entity_id=user.id,
            metadata={"email": user.email, "role": user.role, "via": "invite"},
        )
        log_activity(
            db,
            actor=actor,
            action="invite.accepted",
            entity_type="invite",
            entity_id=invite.id,
            metadata={"email": invite.email, "role": invite.role},
        )
        _commit_new_account(db, SIGNUP_UNAVAILABLE)
    return _start_session(user, agency)
