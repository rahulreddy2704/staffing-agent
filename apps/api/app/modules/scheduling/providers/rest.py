"""What the Google and Microsoft providers share: one authorized request with a single retry
after a refreshed token, and error text safe to show a recruiter (never a token or a raw body)."""

from typing import Any

import httpx

from app.modules.scheduling.oauth import TokenSource
from app.modules.scheduling.providers.base import CalendarError

TIMEOUT_SECONDS = 15.0


def error_message(response: httpx.Response) -> str:
    """The provider's own message for a 4xx, shortened. Google and Graph both nest it under
    `error`."""
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        error = None
    text = (error.get("message") or error.get("code")) if isinstance(error, dict) else error
    return str(text)[:200] if text else f"HTTP {response.status_code}"


def _rate_limited(response: httpx.Response) -> bool:
    return response.status_code == 403 and "ratelimit" in response.text.lower().replace(" ", "")


class RestCalendar:
    def __init__(self, http: httpx.Client, tokens: TokenSource) -> None:
        self._http, self._tokens = http, tokens

    def request(
        self,
        method: str,
        url: str,
        *,
        ok: tuple[int, ...] = (200,),
        quiet: tuple[int, ...] = (),
        json: Any = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Send an authorized request. `ok` statuses return; so do `quiet` ones (an event that
        is already gone), for the caller to look at. Anything else raises CalendarError."""
        for attempt in (0, 1):
            sent = {**(headers or {}), "Authorization": f"Bearer {self._tokens.token()}"}
            try:
                response = self._http.request(
                    method, url, headers=sent, json=json, params=params, timeout=TIMEOUT_SECONDS
                )
            except httpx.HTTPError:
                raise CalendarError(
                    "Couldn't reach the calendar service.", retryable=True
                ) from None
            if response.status_code == 401 and attempt == 0:
                self._tokens.refresh_now()
                continue
            break
        status = response.status_code
        if status in ok or status in quiet:
            return response
        if _rate_limited(response) or status == 429 or status >= 500:
            raise CalendarError("The calendar service is busy. Try again.", retryable=True)
        if status in (401, 403):
            raise CalendarError(
                "The calendar refused access. Connect your calendar again.", reauthorize=True
            )
        raise CalendarError(f"The calendar rejected the request: {error_message(response)}")
