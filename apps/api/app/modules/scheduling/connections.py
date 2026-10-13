"""A recruiter's calendar connection: connect (OAuth), disconnect, and which provider an
interview's calendar work goes to. No HTTP framework here.

`resolve()` returns the recruiter's Google or Microsoft provider when they connected one, and the
built-in .ics email provider otherwise (or when their connection is in error), so an invite
always goes out.
"""

import logging
import uuid
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError, NotFoundError
from app.core.secrets import SecretUnreadableError, decrypt_secret, encrypt_secret
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import User
from app.modules.mailboxes.service import get_mailbox, smtp_config
from app.modules.scheduling import clock, oauth
from app.modules.scheduling.models import CalendarConnection, CalendarProviderName, ConnectionStatus
from app.modules.scheduling.providers.base import CalendarError, CalendarProvider
from app.modules.scheduling.providers.google import GoogleCalendarProvider
from app.modules.scheduling.providers.ics_email import IcsEmailProvider, Mailer
from app.modules.scheduling.providers.microsoft import MicrosoftGraphProvider

logger = logging.getLogger(__name__)
ICS_PROVIDER = "ics_email"


def http_client() -> httpx.Client:
    """The HTTP client for provider calls. Tests replace it with one on a mock transport."""
    return httpx.Client(timeout=15.0)


@dataclass
class Resolved:
    provider: CalendarProvider
    name: str
    tokens: oauth.TokenSource | None = None
    connection_id: uuid.UUID | None = None
    # The connection was in error and the .ics provider stood in.
    fell_back: bool = False


def get_connection(db: Session, user_id: uuid.UUID) -> CalendarConnection | None:
    return db.scalar(select(CalendarConnection).where(CalendarConnection.user_id == user_id))


def mailer_for(db: Session, user_id: uuid.UUID) -> Mailer:
    """The recruiter's own mailbox when it can be read, else the platform's sender."""
    user = db.get(User, user_id)
    name = user.name if user else None
    mailbox = get_mailbox(db, user_id)
    if mailbox is not None:
        try:
            return Mailer(smtp_config(mailbox), mailbox.from_email, mailbox.from_name or name)
        except DomainError:
            logger.warning(
                "mailbox of user %s can't be read; invites use the platform sender", user_id
            )
    return Mailer(None, user.email if user else None, name)


def ics_provider(db: Session, user_id: uuid.UUID) -> IcsEmailProvider:
    return IcsEmailProvider(mailer_for(db, user_id))


def resolve(db: Session, user_id: uuid.UUID, prefer: str | None = None) -> Resolved:
    """The provider for a recruiter's calendar work. `prefer` is the provider an interview's
    event was created on: an event made by email stays on email, and one made on a calendar
    the recruiter has since disconnected or swapped can only be followed up by email."""
    if prefer == ICS_PROVIDER:
        return Resolved(ics_provider(db, user_id), ICS_PROVIDER)
    connection = get_connection(db, user_id)
    if (
        connection is None
        or connection.status is not ConnectionStatus.CONNECTED
        or (prefer is not None and connection.provider.value != prefer)
    ):
        return Resolved(
            ics_provider(db, user_id),
            ICS_PROVIDER,
            fell_back=connection is not None or prefer is not None,
        )
    config = oauth.provider_config(connection.provider)
    if config is None:  # the agency's OAuth app was removed from the settings
        return Resolved(ics_provider(db, user_id), ICS_PROVIDER, fell_back=True)
    try:
        refresh_token = decrypt_secret(connection.refresh_token_encrypted)
        access = (
            decrypt_secret(connection.access_token_encrypted)
            if connection.access_token_encrypted
            else None
        )
    except SecretUnreadableError:
        connection.status, connection.last_error = (
            ConnectionStatus.ERROR,
            "The saved calendar login can't be read. Connect your calendar again.",
        )
        _log(db, connection, "calendar_connection.failed", error=connection.last_error)
        return Resolved(ics_provider(db, user_id), ICS_PROVIDER, fell_back=True)
    http = http_client()
    tokens = oauth.TokenSource(
        config,
        http,
        refresh_token=refresh_token,
        access_token=access,
        expires_at=connection.access_expires_at,
    )
    if connection.provider is CalendarProviderName.GOOGLE:
        provider: CalendarProvider = GoogleCalendarProvider(http, tokens, connection.calendar_id)
    else:
        provider = MicrosoftGraphProvider(
            http, tokens, connection.calendar_id, connection.account_email
        )
    return Resolved(provider, connection.provider.value, tokens, connection.id)


def record_use(db: Session, resolved: Resolved, error: CalendarError | None = None) -> None:
    """After a provider call: save tokens that were refreshed, and note a failure (a revoked
    login marks the connection in error until the recruiter reconnects)."""
    if resolved.connection_id is None:
        return
    connection = db.get(CalendarConnection, resolved.connection_id)
    if connection is None:
        return
    if resolved.tokens is not None and resolved.tokens.changed:
        connection.refresh_token_encrypted = encrypt_secret(resolved.tokens.refresh_token)
        expires = resolved.tokens.expires_at
        connection.access_expires_at = expires
        connection.access_token_encrypted = encrypt_secret(resolved.tokens.token())
        resolved.tokens.changed = False
    if error is None:
        connection.last_used_at, connection.last_error = clock.now(), None
        return
    connection.last_error = error.message[:500]
    if error.reauthorize:
        connection.status = ConnectionStatus.ERROR
    _log(
        db,
        connection,
        "calendar_connection.failed",
        error=error.message,
        reconnect=error.reauthorize,
    )


def _log(
    db: Session,
    connection: CalendarConnection,
    action: str,
    tenant: TenantContext | None = None,
    **meta: object,
) -> None:
    log_activity(
        db,
        actor=tenant.actor if tenant else Actor.system(),
        action=action,
        entity_type="calendar_connection",
        entity_id=connection.id,
        metadata={"provider": connection.provider, "user_id": connection.user_id, **meta},
    )


# --- The Settings → Calendar tab ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CalendarStatus:
    connection: CalendarConnection | None
    configured: list[CalendarProviderName]


def status(tenant: TenantContext) -> CalendarStatus:
    return CalendarStatus(get_connection(tenant.db, tenant.user_id), oauth.configured_providers())


def connect(tenant: TenantContext, provider: CalendarProviderName) -> str:
    """The provider's authorization URL, with a signed state for this user."""
    config = oauth.provider_config(provider)
    if config is None:
        raise DomainError(
            f"{provider.value.title()} Calendar isn't set up for this installation yet. "
            "Invites are emailed as calendar files until it is."
        )
    state = oauth.make_state(tenant.user_id, tenant.agency_id, provider, now=clock.now())
    return oauth.authorization_url(config, state)


def complete(
    tenant: TenantContext, provider: CalendarProviderName, code: str, state: str
) -> CalendarConnection:
    """The OAuth callback: check the state belongs to this user, exchange the code, save the
    refresh token encrypted. Reconnecting replaces the old connection."""
    parsed = oauth.read_state(state)
    if (
        parsed is None
        or parsed.provider is not provider
        or parsed.user_id != tenant.user_id
        or parsed.agency_id != tenant.agency_id
    ):
        raise DomainError("The calendar sign-in expired or isn't yours. Start again.")
    config = oauth.provider_config(provider)
    if config is None:
        raise DomainError("This calendar isn't set up for this installation.")
    db = tenant.db
    http = http_client()
    try:
        tokens = oauth.exchange_code(config, code, http)
        if not tokens.refresh_token:
            raise CalendarError(
                "The calendar didn't allow offline access. Connect again and accept every request."
            )
        email = oauth.account_email(config, tokens.access_token, http)
    except CalendarError as exc:
        raise DomainError(exc.message) from None
    finally:
        http.close()
    connection = get_connection(db, tenant.user_id)
    created = connection is None
    if connection is None:
        connection = CalendarConnection(user_id=tenant.user_id)
        db.add(connection)
    connection.provider = provider
    connection.account_email = email
    connection.calendar_id = "primary"
    connection.refresh_token_encrypted = encrypt_secret(tokens.refresh_token)
    connection.access_token_encrypted = encrypt_secret(tokens.access_token)
    connection.access_expires_at = tokens.expires_at
    connection.status, connection.last_error = ConnectionStatus.CONNECTED, None
    db.flush()
    _log(
        db,
        connection,
        "calendar_connection.created" if created else "calendar_connection.updated",
        tenant,
    )
    db.commit()
    return connection


def disconnect(tenant: TenantContext) -> None:
    """Delete the connection and revoke the grant where the provider has a way to."""
    db = tenant.db
    connection = get_connection(db, tenant.user_id)
    if connection is None:
        raise NotFoundError("No calendar is connected.")
    config = oauth.provider_config(connection.provider)
    if config is not None:
        try:
            http = http_client()
            try:
                oauth.revoke(config, decrypt_secret(connection.refresh_token_encrypted), http)
            finally:
                http.close()
        except SecretUnreadableError:
            pass
    _log(db, connection, "calendar_connection.deleted", tenant)
    db.delete(connection)
    db.commit()
