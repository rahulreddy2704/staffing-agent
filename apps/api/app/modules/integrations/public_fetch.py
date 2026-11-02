"""Polite reads of public web pages for the free requirement source (see public_site.py).

What it does: reads robots.txt first and obeys it, identifies itself with a bot User-Agent,
waits between requests to the same host, and stops at the first sign that the site is refusing
us. A refusal is never retried with a different identity.

What it never does: spoof TLS or browser fingerprints, run stealth browsers, solve challenges
(CAPTCHA, Cloudflare Turnstile and the like), rotate proxies or addresses, or log in. When a site
refuses, the run falls back to a paid provider (sources/runner.py).
"""

import ipaddress
import socket
import time
from urllib import robotparser
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings
from app.modules.integrations.errors import (
    IntegrationError,
    RequestRejectedError,
    ServiceUnavailableError,
)

TIMEOUT_SECONDS = 15.0
MIN_GAP_SECONDS = 5.0
MAX_BYTES = 2_000_000
# Statuses that mean "not for you": a block, a login wall or a rate limit.
REFUSED_STATUSES = frozenset({401, 403, 429})
CHALLENGE_MARKERS = (
    "captcha",
    "cf-challenge",
    "challenge-platform",
    "verify you are human",
    "are you a robot",
)


class SiteRefused(IntegrationError):
    """The site or its robots.txt says no. Not retried; the source can fall back to a paid one."""


def user_agent() -> str:
    return f"StaffPilotBot/1.0 (+{get_settings().web_app_url.rstrip('/')}/bot)"


def host_addresses(hostname: str) -> list[str]:
    try:
        return [info[4][0].split("%")[0] for info in socket.getaddrinfo(hostname, None)]
    except socket.gaierror:
        raise ServiceUnavailableError("Couldn't reach the site. Try again later.") from None


def _public_address(hostname: str) -> str:
    """Sources name the sites to read, so a name must not reach internal services or cloud
    metadata. Every address the name resolves to has to be public; returns the first."""
    addresses = host_addresses(hostname)
    for address in addresses:
        if not ipaddress.ip_address(address).is_global:
            raise RequestRejectedError("That address is on a private network, so it wasn't read.")
    return addresses[0]


def _pinned(url: str) -> tuple[str, dict[str, str], dict[str, str]]:
    """The request to send for `url` with its host pinned to the address just checked.

    Checking a name and then letting the client resolve it again lets DNS answer differently
    the second time (rebinding), so the connection goes to the checked address. The original
    host still goes in Host, and the name still goes in TLS SNI so the certificate matches."""
    parts = urlsplit(url)
    if parts.hostname is None:
        raise RequestRejectedError("That link isn't a web address.")
    address = _public_address(parts.hostname)
    ip = f"[{address}]" if ":" in address else address
    port = f":{parts.port}" if parts.port else ""
    pinned = parts._replace(netloc=f"{ip}{port}").geturl()
    return pinned, {"Host": parts.netloc}, {"sni_hostname": parts.hostname}


class PoliteSession:
    """One run's reads. Keeps each host's robots.txt and pacing for the length of the run."""

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": user_agent(), "Accept": "text/html"},
            follow_redirects=False,
        )
        self._robots: dict[str, robotparser.RobotFileParser] = {}
        self._last_read: dict[str, float] = {}

    def _rules(self, origin: str) -> robotparser.RobotFileParser:
        if origin in self._robots:
            return self._robots[origin]
        parser = robotparser.RobotFileParser()
        try:
            url, headers, extensions = _pinned(f"{origin}/robots.txt")
            response = self._client.get(url, headers=headers, extensions=extensions)
        except httpx.HTTPError:
            raise ServiceUnavailableError(
                "Couldn't reach the site's robots.txt. Try again later."
            ) from None
        if response.status_code in REFUSED_STATUSES:
            parser.disallow_all = True
        elif response.status_code == 404:
            parser.allow_all = True
        elif response.status_code >= 500:
            raise ServiceUnavailableError("The site's robots.txt is unavailable. Try again later.")
        else:
            parser.parse(response.text.splitlines())
        self._robots[origin] = parser
        return parser

    def _pace(self, host: str) -> None:
        last = self._last_read.get(host)
        if last is not None:
            wait = MIN_GAP_SECONDS - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
        self._last_read[host] = time.monotonic()

    def get(self, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise RequestRejectedError("That link isn't a web address.")
        origin = f"{parts.scheme}://{parts.netloc}"
        if not self._rules(origin).can_fetch(user_agent(), url):
            raise SiteRefused("The site's robots.txt doesn't allow this page, so it wasn't read.")
        self._pace(parts.netloc)
        pinned, headers, extensions = _pinned(url)
        try:
            response = self._client.get(pinned, headers=headers, extensions=extensions)
        except httpx.TimeoutException:
            raise ServiceUnavailableError(
                "The site took too long to answer. Try again later."
            ) from None
        except httpx.HTTPError:
            raise ServiceUnavailableError("Couldn't reach the site. Try again later.") from None
        if response.status_code in REFUSED_STATUSES:
            raise SiteRefused(
                f"The site answered {response.status_code} and refuses automated reads."
            )
        if 300 <= response.status_code < 400:
            raise SiteRefused("The site redirected this page. List the final address instead.")
        if response.status_code == 404:
            raise RequestRejectedError("That page isn't on the site any more.")
        if response.status_code >= 500:
            raise ServiceUnavailableError("The site had an error. Try again later.")
        if response.status_code != 200:
            raise RequestRejectedError(f"The site answered {response.status_code}.")
        text = response.text[:MAX_BYTES]
        lowered = text.lower()
        if any(marker in lowered for marker in CHALLENGE_MARKERS):
            raise SiteRefused(
                "The site showed a verification challenge. It wasn't solved, and it isn't retried."
            )
        return text
