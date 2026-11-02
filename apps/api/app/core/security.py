"""Password hashing, signed access tokens, one-time URL tokens and roles."""

import base64
import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.profiles import CHEAPEST

from app.core.config import get_settings

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "staffpilot"


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    RECRUITER = "recruiter"
    # Works the bench only: no jobs, outreach, inbox or submittals (see modules/auth/access.py).
    BENCH_SALES = "bench_sales"


@lru_cache
def _hasher() -> PasswordHasher:
    # Argon2id with the library's recommended cost; the cheapest profile keeps tests fast.
    if get_settings().environment == "test":
        return PasswordHasher.from_parameters(CHEAPEST)
    return PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher().hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher().verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher().check_needs_rehash(password_hash)


@lru_cache
def _dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(16))


def burn_password_check(password: str) -> None:
    """Spend the same time as a real check, so unknown emails can't be told apart by timing."""
    verify_password(_dummy_hash(), password)


class InvalidAccessToken(Exception):
    pass


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    agency_id: uuid.UUID
    expires_at: datetime
    session_version: int


def create_access_token(
    user_id: uuid.UUID,
    agency_id: uuid.UUID,
    *,
    session_version: int = 0,
    now: datetime | None = None,
) -> tuple[str, datetime]:
    """`session_version` must equal users.session_version when the token is used. Bumping that
    column (logout, password change, reset, deactivation) ends every token issued before."""
    settings = get_settings()
    issued_at = now or datetime.now(UTC)
    expires_at = issued_at + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(user_id),
        "agency_id": str(agency_id),
        "sv": session_version,
        "typ": "access",
        "iss": JWT_ISSUER,
        "iat": issued_at,
        "exp": expires_at,
    }
    token = jwt.encode(payload, settings.secret_key.get_secret_value(), algorithm=JWT_ALGORITHM)
    return token, expires_at


def decode_access_token(token: str) -> AccessTokenClaims:
    try:
        payload = jwt.decode(
            token,
            get_settings().secret_key.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "iss", "sub", "sv"]},
        )
        if payload.get("typ") != "access":
            raise InvalidAccessToken("not an access token")
        return AccessTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            agency_id=uuid.UUID(payload["agency_id"]),
            expires_at=datetime.fromtimestamp(payload["exp"], UTC),
            session_version=int(payload["sv"]),
        )
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
        raise InvalidAccessToken(str(exc)) from exc


def new_token_nonce() -> str:
    return secrets.token_hex(16)


def derive_url_token(purpose: str, *parts: str) -> str:
    """A token for links (invites now, screening links in C5), recomputable on demand.

    HMAC-SHA256 over the purpose and non-secret parts (a row id and a random nonce), keyed
    from SECRET_KEY. Workers recompute it instead of receiving it, so the token never sits in
    the broker, task logs or the database; a new nonce invalidates the old link. Store only
    hash_url_token(token) for lookups.
    """
    secret = get_settings().secret_key.get_secret_value().encode()
    key = hmac.new(secret, b"staffpilot url tokens", hashlib.sha256).digest()
    mac = hmac.new(key, "\x1f".join((purpose, *parts)).encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def hash_url_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
