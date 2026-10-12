"""OAuth 2.0 authorization-code flow for Google Calendar and Microsoft Graph.

The connect endpoint returns the provider's authorization URL with a signed `state` (who is
connecting, for which provider, valid ten minutes); the callback checks the state against the
signed-in user and exchanges the code. Refresh tokens are stored encrypted with
app/core/secrets.py, the helper BS1 and BS5 use for saved credentials. A provider is off until
its client id and secret are configured.

The HTTP calls take an httpx.Client so tests answer them with recorded responses; nothing here
reaches Google or Microsoft unless a real client is passed.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
import jwt

from app.core.config import get_settings
from app.modules.scheduling.models import CalendarProviderName
from app.modules.scheduling.providers.base import CalendarError

STATE_MINUTES = 10
EXPIRY_MARGIN = timedelta(seconds=60)
STATE_TYPE = "calendar_oauth"
ERROR_TEXT = {
    "invalid_grant": "The calendar login expired or was revoked. Connect your calendar again.",
    "invalid_client": "The calendar app's client id or secret is wrong. Ask an admin to check it.",
    "access_denied": "Calendar access wasn't granted.",
}


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    name: CalendarProviderName
    client_id: str
    client_secret: str
    authorize_url: str
    token_url: str
    scopes: tuple[str, ...]
    revoke_url: str | None
    userinfo_url: str
    extra_authorize: tuple[tuple[str, str], ...] = ()


def provider_config(name: CalendarProviderName) -> ProviderConfig | None:
    """The provider's OAuth app settings, or None when the agency hasn't configured it."""
    settings = get_settings()
    if name is CalendarProviderName.GOOGLE:
        secret = settings.google_calendar_client_secret
        if not (settings.google_calendar_client_id and secret):
            return None
        return ProviderConfig(
            name=name,
            client_id=settings.google_calendar_client_id,
            client_secret=secret.get_secret_value(),
            authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            scopes=(
                "openid",
                "email",
                "https://www.googleapis.com/auth/calendar.events",
                "https://www.googleapis.com/auth/calendar.freebusy",
            ),
            revoke_url="https://oauth2.googleapis.com/revoke",
            userinfo_url="https://openidconnect.googleapis.com/v1/userinfo",
            # offline + consent: Google only returns a refresh token on the first consent.
            extra_authorize=(("access_type", "offline"), ("prompt", "consent")),
        )
    secret = settings.microsoft_calendar_client_secret
    if not (settings.microsoft_calendar_client_id and secret):
        return None
    base = f"https://login.microsoftonline.com/{settings.microsoft_calendar_tenant}/oauth2/v2.0"
    return ProviderConfig(
        name=name,
        client_id=settings.microsoft_calendar_client_id,
        client_secret=secret.get_secret_value(),
        authorize_url=f"{base}/authorize",
        token_url=f"{base}/token",
        scopes=("offline_access", "User.Read", "Calendars.ReadWrite"),
        revoke_url=None,  # Microsoft has no per-token revoke; the saved tokens are deleted
        userinfo_url="https://graph.microsoft.com/v1.0/me",
        extra_authorize=(("response_mode", "query"), ("prompt", "select_account")),
    )


def configured_providers() -> list[CalendarProviderName]:
    return [name for name in CalendarProviderName if provider_config(name) is not None]


def redirect_uri(name: CalendarProviderName) -> str:
    return f"{get_settings().api_public_url}/api/v1/calendar/callback/{name.value}"


# --- state --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class State:
    user_id: uuid.UUID
    agency_id: uuid.UUID
    provider: CalendarProviderName


def make_state(
    user_id: uuid.UUID,
    agency_id: uuid.UUID,
    provider: CalendarProviderName,
    *,
    now: datetime | None = None,
) -> str:
    issued = now or datetime.now(UTC)
    payload = {
        "typ": STATE_TYPE,
        "sub": str(user_id),
        "agency_id": str(agency_id),
        "provider": provider.value,
        "jti": uuid.uuid4().hex,
        "exp": issued + timedelta(minutes=STATE_MINUTES),
    }
    return jwt.encode(payload, get_settings().secret_key.get_secret_value(), algorithm="HS256")


def read_state(state: str) -> State | None:
    """The signed state, or None when it is forged, expired or for something else."""
    try:
        payload = jwt.decode(
            state,
            get_settings().secret_key.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "provider"]},
        )
        if payload.get("typ") != STATE_TYPE:
            return None
        return State(
            uuid.UUID(payload["sub"]),
            uuid.UUID(payload["agency_id"]),
            CalendarProviderName(payload["provider"]),
        )
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None


def authorization_url(config: ProviderConfig, state: str) -> str:
    params = [
        ("client_id", config.client_id),
        ("redirect_uri", redirect_uri(config.name)),
        ("response_type", "code"),
        ("scope", " ".join(config.scopes)),
        ("state", state),
        *config.extra_authorize,
    ]
    return f"{config.authorize_url}?{urlencode(params)}"


# --- tokens -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Tokens:
    access_token: str
    refresh_token: str | None
    expires_at: datetime


def _token_error(response: httpx.Response) -> CalendarError:
    try:
        code = str(response.json().get("error", ""))
    except ValueError:
        code = ""
    if response.status_code >= 500 or response.status_code == 429:
        return CalendarError("The calendar service is unavailable. Try again.", retryable=True)
    reauthorize = code in ("invalid_grant", "access_denied")
    return CalendarError(
        ERROR_TEXT.get(code, f"The calendar service refused the login ({response.status_code})."),
        reauthorize=reauthorize,
    )


def _post_token(config: ProviderConfig, form: dict[str, str], http: httpx.Client) -> Tokens:
    try:
        response = http.post(config.token_url, data=form, headers={"Accept": "application/json"})
    except httpx.HTTPError:
        raise CalendarError(
            "Couldn't reach the calendar service. Try again.", retryable=True
        ) from None
    if response.status_code != 200:
        raise _token_error(response)
    body = response.json()
    try:
        expires = int(body.get("expires_in", 3600))
        return Tokens(
            body["access_token"],
            body.get("refresh_token"),
            datetime.now(UTC) + timedelta(seconds=expires),
        )
    except (KeyError, ValueError, TypeError):
        raise CalendarError("The calendar service sent an unexpected answer.") from None


def exchange_code(config: ProviderConfig, code: str, http: httpx.Client) -> Tokens:
    return _post_token(
        config,
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri(config.name),
            "client_id": config.client_id,
            "client_secret": config.client_secret,
        },
        http,
    )


def refresh(config: ProviderConfig, refresh_token: str, http: httpx.Client) -> Tokens:
    tokens = _post_token(
        config,
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": config.client_id,
            "client_secret": config.client_secret,
        },
        http,
    )
    # Providers may rotate the refresh token (Microsoft does); keep the old one if they don't.
    return Tokens(tokens.access_token, tokens.refresh_token or refresh_token, tokens.expires_at)


def account_email(config: ProviderConfig, access_token: str, http: httpx.Client) -> str | None:
    try:
        response = http.get(
            config.userinfo_url, headers={"Authorization": f"Bearer {access_token}"}
        )
        body = response.json() if response.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        return None
    email = body.get("email") or body.get("mail") or body.get("userPrincipalName")
    return str(email).lower() if email else None


def revoke(config: ProviderConfig, token: str, http: httpx.Client) -> None:
    """Best effort: Google revokes the grant; Microsoft has no such call."""
    if config.revoke_url is None:
        return
    try:
        http.post(config.revoke_url, data={"token": token})
    except httpx.HTTPError:
        return


class TokenSource:
    """The access token for one connection: refreshed when it is missing or about to expire.
    `changed` says the stored tokens need saving."""

    def __init__(
        self,
        config: ProviderConfig,
        http: httpx.Client,
        *,
        refresh_token: str,
        access_token: str | None = None,
        expires_at: datetime | None = None,
    ) -> None:
        self._config, self._http = config, http
        self.refresh_token = refresh_token
        self._access, self._expires = access_token, expires_at
        self.changed = False

    @property
    def expires_at(self) -> datetime | None:
        return self._expires

    def token(self) -> str:
        fresh = self._expires is not None and self._expires - EXPIRY_MARGIN > datetime.now(UTC)
        if self._access is None or not fresh:
            self.refresh_now()
        assert self._access is not None
        return self._access

    def refresh_now(self) -> str:
        tokens = refresh(self._config, self.refresh_token, self._http)
        self._access, self._expires = tokens.access_token, tokens.expires_at
        self.refresh_token = tokens.refresh_token or self.refresh_token
        self.changed = True
        return tokens.access_token
