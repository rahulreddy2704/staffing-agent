"""Refuses writes that a browser sends from another site.

The session cookie is SameSite=Lax, which already keeps most cross-site writes from carrying it.
This check is the second layer: a write with an Origin the app doesn't serve is refused. A bearer
token is not checked, because a browser never attaches one by itself.
"""

import json

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import get_settings

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class OriginCheckMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in SAFE_METHODS:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin is None or "authorization" in headers or origin in _allowed_origins():
            await self.app(scope, receive, send)
            return
        body = json.dumps({"detail": "Cross-site request refused."}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def _allowed_origins() -> set[str]:
    settings = get_settings()
    return {origin.rstrip("/") for origin in [settings.web_app_url, *settings.cors_origins]}
