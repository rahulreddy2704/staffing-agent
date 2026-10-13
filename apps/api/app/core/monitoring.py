"""Error monitoring (Sentry). Off unless SENTRY_DSN is set.

What leaves the process is limited to the error, its stack frames (no local variables), the
HTTP method and status, and the release. Request bodies, headers, URLs (invite, screen and
booking links carry tokens in the path), breadcrumbs and extra data are dropped, because resume
text and candidate details can reach any of them. Validation errors echo the input they rejected,
so their messages are replaced as well.
"""

import logging
from typing import Any

import sentry_sdk

from app.core.config import Settings

logger = logging.getLogger(__name__)

# Exception types whose message is built from the input they rejected.
INPUT_ECHOING_ERRORS = frozenset({"ValidationError", "LLMValidationError"})


def scrub(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any] | None:
    event.pop("breadcrumbs", None)
    event.pop("extra", None)
    event.pop("contexts", None)
    request = event.get("request")
    if request is not None:
        event["request"] = {"method": request.get("method")}
    for exc in event.get("exception", {}).get("values", []):
        if exc.get("type") in INPUT_ECHOING_ERRORS:
            exc["value"] = "[scrubbed]"
    return event


def init_monitoring(settings: Settings) -> bool:
    """Start Sentry when a DSN is configured. Returns whether it is on."""
    if not settings.sentry_dsn:
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environment,
        send_default_pii=False,
        include_local_variables=False,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        before_send=scrub,
        before_breadcrumb=lambda crumb, hint: None,
    )
    logger.info("error monitoring on (environment=%s)", settings.environment)
    return True
