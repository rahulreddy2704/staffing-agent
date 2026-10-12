"""AI audit: which agency each model call was made for, and what went in and came out (as hashes).

Every call needs a scope, the agency it's made for. The scope comes from the caller's context:
the signed-in user's token (AiScopeMiddleware), or the tenant session a worker or public route
opens (tenant_session sets it). A call with no scope is refused. Only the explicit system scope
(`ai_scope(SYSTEM)`) runs without an agency, and it writes no database row, just a log line.

A row holds no prompt and no output, only their SHA-256 hashes, the prompt name, the model the
provider served, token counts and the outcome. That keeps the trail useful for "which prompt and
model produced this" without storing resume text in a second place.
"""

import hashlib
import json
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import Any, Literal

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from app.ai.errors import MissingAgencyError

logger = logging.getLogger(__name__)
SYSTEM: Literal["system"] = "system"
_Scope = uuid.UUID | Literal["system"] | None
_scope: ContextVar[_Scope] = ContextVar("ai_scope", default=None)


def current_scope() -> uuid.UUID | Literal["system"]:
    value = _scope.get()
    if value is None:
        raise MissingAgencyError("AI call with no agency in scope")
    return value


def set_scope(value: uuid.UUID | Literal["system"]) -> Token:
    return _scope.set(value)


@contextmanager
def ai_scope(value: uuid.UUID | Literal["system"]) -> Iterator[None]:
    token = _scope.set(value)
    try:
        yield
    finally:
        _scope.reset(token)


def digest(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def record(
    *,
    scope: uuid.UUID | Literal["system"],
    prompt: str,
    model: str,
    status: str,
    input_hash: str,
    output_hash: str | None,
    request_id: str | None,
    input_tokens: int,
    output_tokens: int,
    latency_ms: int,
) -> None:
    if scope == SYSTEM:
        logger.info("ai call (system) prompt=%s model=%s status=%s", prompt, model, status)
        return
    # Imported here: tenancy imports this module for its scope hook.
    from app.ai.models import AiCall
    from app.core.tenancy import tenant_session

    try:
        with tenant_session(scope) as db:
            db.add(
                AiCall(
                    agency_id=scope,
                    prompt=prompt[:120],
                    model=model[:120],
                    status=status[:40],
                    input_sha256=input_hash,
                    output_sha256=output_hash,
                    request_id=(request_id or "")[:120] or None,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=latency_ms,
                )
            )
            db.commit()
    except Exception:
        # The call's result is already in hand; a failed audit write is logged, not raised.
        logger.exception("could not write the AI audit row for agency %s", scope)


class AiScopeMiddleware:
    """Sets the AI scope from the signed-in user's token, for the whole request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token_scope = _scope_from_token(Request(scope))
        if token_scope is None:
            await self.app(scope, receive, send)
            return
        token = set_scope(token_scope)
        try:
            await self.app(scope, receive, send)
        finally:
            _scope.reset(token)


def _scope_from_token(request: Request) -> uuid.UUID | None:
    from app.core.config import get_settings
    from app.core.security import InvalidAccessToken, decode_access_token

    settings = get_settings()
    authorization = request.headers.get("authorization", "")
    token = (
        authorization.removeprefix("Bearer ").strip()
        if authorization.startswith("Bearer ")
        else request.cookies.get(settings.session_cookie_name)
    )
    if not token:
        return None
    try:
        return decode_access_token(token).agency_id
    except InvalidAccessToken:
        return None
