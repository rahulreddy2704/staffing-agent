"""Jobs-data providers for the BS1 job-board adapters.

- Apify runs a scraper "actor" and returns its dataset (Dice has no licensed feed; its terms
  forbid scraping, a risk the agency accepts by turning a Dice source on).
- TheirStack is a licensed jobs feed; its postings come from LinkedIn, Indeed and others.

Rate limits (429), provider errors (5xx) and timeouts are retried with backoff; a refused key
or request is not. Every call logs the provider, status, item count and latency, never keys.
"""

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx

from app.modules.integrations.errors import (
    CredentialsRejectedError,
    RequestRejectedError,
    ServiceUnavailableError,
)

logger = logging.getLogger(__name__)

ATTEMPTS = 3
MAX_RETRY_WAIT = 60.0


def _retry_wait(response: httpx.Response | None, attempt: int) -> float:
    header = response.headers.get("Retry-After") if response is not None else None
    if header and header.strip().isdigit():
        return min(float(header), MAX_RETRY_WAIT)
    return min(2.0 * 3 ** (attempt - 1), MAX_RETRY_WAIT)


def _error_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    if isinstance(body, dict):
        error = body.get("error")
        message = error.get("message") if isinstance(error, dict) else error or body.get("detail")
        if isinstance(message, str):
            return f": {message[:200]}"
    return ""


class _Provider:
    NAME = ""

    def __init__(
        self,
        token: str,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 60.0,
        attempts: int = ATTEMPTS,
    ) -> None:
        self._token = token
        self._attempts = attempts
        self._client = client
        self._sleep = sleep
        self._timeout = timeout

    def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        for attempt in range(1, self._attempts + 1):
            started = time.perf_counter()
            response: httpx.Response | None = None
            try:
                if self._client is not None:
                    response = self._client.request(method, url, headers=headers, **kwargs)
                else:
                    with httpx.Client(timeout=self._timeout) as client:
                        response = client.request(method, url, headers=headers, **kwargs)
            except httpx.HTTPError as exc:
                problem = f"{self.NAME} request failed ({type(exc).__name__})"
            else:
                logger.info(
                    "%s call %s status=%d latency_ms=%d", self.NAME, url.split("?")[0],
                    response.status_code, round((time.perf_counter() - started) * 1000),
                )  # fmt: skip
                status = response.status_code
                if status in (401, 403):
                    raise CredentialsRejectedError(f"{self.NAME} rejected the API key.")
                if status == 408 or status == 429 or status >= 500:
                    problem = f"{self.NAME} returned {status}"
                elif status >= 400:
                    raise RequestRejectedError(
                        f"{self.NAME} refused the request ({status}){_error_detail(response)}"
                    )
                else:
                    return response
            if attempt == self._attempts:
                raise ServiceUnavailableError(f"{problem}. It will be tried again on the next run.")
            logger.warning("%s: %s (attempt %d); retrying", self.NAME, problem, attempt)
            self._sleep(_retry_wait(response, attempt))
        raise AssertionError("unreachable")


class ApifyClient(_Provider):
    NAME = "Apify"
    API = "https://api.apify.com/v2"

    def run_actor(
        self, actor_id: str, run_input: dict[str, Any], *, max_items: int, wait_seconds: int = 240
    ) -> list[dict[str, Any]]:
        """Run an actor and return its dataset items. `max_items` also caps what a
        pay-per-result actor can charge."""
        response = self._send(
            "POST",
            f"{self.API}/acts/{actor_id}/run-sync-get-dataset-items",
            params={"timeout": wait_seconds, "maxItems": max_items, "format": "json", "clean": 1},
            json=run_input,
            timeout=wait_seconds + 30,
        )
        items = response.json()
        if not isinstance(items, list):
            raise RequestRejectedError("Apify returned something other than a list of items.")
        return [item for item in items if isinstance(item, dict)][:max_items]

    def check(self) -> str:
        data = self._send("GET", f"{self.API}/users/me").json().get("data", {})
        return str(data.get("username") or "your account")

    def actor(self, actor_id: str) -> str:
        data = self._send("GET", f"{self.API}/acts/{actor_id}").json().get("data", {})
        return str(data.get("title") or data.get("name") or actor_id)


class TheirStackClient(_Provider):
    NAME = "TheirStack"
    API = "https://api.theirstack.com"

    def search_jobs(self, filters: dict[str, Any], *, limit: int) -> list[dict[str, Any]]:
        body = {"page": 0, "limit": limit, "include_total_results": False, **filters}
        data = self._send("POST", f"{self.API}/v1/jobs/search", json=body).json()
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise RequestRejectedError("TheirStack returned an unexpected response.")
        return [item for item in items if isinstance(item, dict)][:limit]


def apify(token: str, **options: Any) -> ApifyClient:
    return ApifyClient(token, **options)


def theirstack(token: str, **options: Any) -> TheirStackClient:
    return TheirStackClient(token, **options)
