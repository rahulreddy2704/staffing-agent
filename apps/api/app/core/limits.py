"""Request limits: body size, requests per client IP, and attempts on the sign-in endpoints.

FastAPI parses multipart uploads before dependencies (authentication included) run, so a
limit inside an endpoint would come too late: anyone could make the server spool a huge body.
This middleware refuses oversized bodies up front (by Content-Length) and while streaming
(for chunked requests).
"""

import json
import re
import threading
import time
from collections import Counter
from collections.abc import Callable, Sequence

from fastapi import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.errors import TooManyRequestsError

DEFAULT_MAX_BODY_BYTES = 1024 * 1024


class FixedWindowLimiter:
    """Counts hits per key in the current minute.

    Kept in this process's memory (the app has no Redis client of its own): each API process
    counts on its own and a restart forgets. The production compose runs one API process.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._window = -1
        self._counts: Counter[tuple[str, str]] = Counter()

    def allow(self, key: tuple[str, str], limit: int) -> bool:
        window = int(time.monotonic() // 60)
        with self._lock:
            if window != self._window:
                self._window, self._counts = window, Counter()
            self._counts[key] += 1
            return self._counts[key] <= limit

    def reset(self) -> None:
        with self._lock:
            self._counts.clear()


auth_limiter = FixedWindowLimiter()
api_limiter = FixedWindowLimiter()


def client_ip(scope: Scope) -> str:
    """The client's IP as the edge proxy saw it.

    The socket peer is the proxy, so it can't identify a user. Each trusted proxy appends the
    address it received to X-Forwarded-For, so the entry `trusted_proxy_hops` from the right is
    the client. Entries to its left were written by the client and are ignored, so a spoofed
    header can't buy a fresh bucket. Uvicorn's own rewrite is not used: with FORWARDED_ALLOW_IPS
    set to "*" it takes the leftmost entry, which is exactly the one a client controls."""
    hops = get_settings().trusted_proxy_hops
    forwarded = [v for name, v in scope.get("headers", []) if name == b"x-forwarded-for"]
    entries = [e.strip() for e in b", ".join(forwarded).decode("latin1").split(",") if e.strip()]
    if hops and len(entries) >= hops:
        return entries[-hops]
    client = scope.get("client")
    return client[0] if client else "unknown"


def limit_per_ip(bucket: str) -> Callable[[Request], None]:
    """Dependency: AUTH_RATE_LIMIT_PER_MINUTE attempts per client IP on `bucket`."""

    def dependency(request: Request) -> None:
        ip = client_ip(request.scope)
        if not auth_limiter.allow((bucket, ip), get_settings().auth_rate_limit_per_minute):
            raise TooManyRequestsError("Too many attempts. Wait a minute and try again.")

    return dependency


# Signed by the provider (Stripe, Twilio, SendGrid) or the inbound-mail route's own token; they
# come from a few provider addresses, so a per-IP cap would drop real events.
UNCAPPED_PATHS = re.compile(r".*/(webhooks?|inbound)(/.*)?")


class ApiRateLimitMiddleware:
    """Caps requests per client IP per minute on the whole API. Pure ASGI, so it sees every
    request, including those that fail before a route runs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or UNCAPPED_PATHS.fullmatch(scope["path"]):
            await self.app(scope, receive, send)
            return
        if api_limiter.allow(("api", client_ip(scope)), get_settings().api_rate_limit_per_minute):
            await self.app(scope, receive, send)
            return
        body = json.dumps({"detail": "Too many requests. Wait a minute and try again."}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"retry-after", b"60"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


class _BodyTooLarge(Exception):
    pass


class BodySizeLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        routes: Sequence[tuple[str, int]] = (),
        default: int = DEFAULT_MAX_BODY_BYTES,
    ) -> None:
        self.app = app
        self.routes = [(re.compile(pattern), limit) for pattern, limit in routes]
        self.default = default

    def _limit(self, path: str) -> int:
        return next(
            (limit for pattern, limit in self.routes if pattern.fullmatch(path)), self.default
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self._limit(scope["path"])
        length = dict(scope["headers"]).get(b"content-length")
        if length is not None and (not length.isdigit() or int(length) > limit):
            await _too_large(send, limit)
            return

        received = 0
        started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _BodyTooLarge
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not started:
                await _too_large(send, limit)


async def _too_large(send: Send, limit: int) -> None:
    megabytes = limit / (1024 * 1024)
    body = json.dumps({"detail": f"The request is too large (limit {megabytes:g} MB)."}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
