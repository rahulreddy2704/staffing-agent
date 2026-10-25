"""Open roles from public listing pages a site allows us to read: the free path.

The adapter reads each listing page the agency names, follows its job links on the same site,
and reads up to MAX_POSTINGS posting pages. Parsing uses the Scrapling parser. All network
reads go through integrations/public_fetch.py, which obeys robots.txt and stops at a refusal.
A refusal raises SiteRefused, and the runner moves the agency to a paid source when one is set.
"""

import re
from typing import Any, ClassVar
from urllib.parse import urljoin, urlsplit

from pydantic import Field, field_validator
from scrapling.parser import Selector

from app.modules.integrations.public_fetch import PoliteSession
from app.modules.sources.adapters.base import AdapterConfig, FetchedPosting, FetchResult

MAX_LISTINGS = 5
MAX_POSTINGS = 10
MAX_TEXT = 20_000
# A link is a posting when its address names a role, e.g. /jobs/123 or /careers/java-developer.
POSTING_PATH = re.compile(r"/(jobs?|careers?|positions?|openings?|requisitions?|vacancies)/", re.I)
TITLE_LENGTHS = range(6, 121)


class PublicSiteConfig(AdapterConfig):
    urls: list[str] = Field(
        title="Listing pages",
        min_length=1,
        max_length=MAX_LISTINGS,
        description="Listing pages that publish open roles (http or https)",
    )
    fallback_source_id: str | None = Field(
        default=None,
        title="Paid source to fall back to",
        description="A paid source to run when this site refuses us",
    )

    @field_validator("urls")
    @classmethod
    def _web_addresses(cls, urls: list[str]) -> list[str]:
        for url in urls:
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https") or not parts.hostname:
                raise ValueError("Each listing must be a full http or https address.")
        return urls


def _titled_links(html: str, listing: str) -> list[tuple[str, str]]:
    """(absolute address, link text) for each posting link on the listing's own site."""
    host = urlsplit(listing).netloc
    found: dict[str, str] = {}
    for anchor in Selector(html).css("a"):
        href = anchor.attrib.get("href")
        text = " ".join(" ".join(anchor.css("::text").getall()).split())
        if not href or len(text) not in TITLE_LENGTHS:
            continue
        address = urljoin(listing, href)
        if urlsplit(address).netloc != host or not POSTING_PATH.search(urlsplit(address).path):
            continue
        found.setdefault(address, text)
    return list(found.items())


def _page_text(html: str) -> str:
    selector = Selector(html)
    parts = selector.xpath(
        "//body//text()[not(ancestor::script) and not(ancestor::style)]"
    ).getall()
    return " ".join(" ".join(parts).split())[:MAX_TEXT]


class PublicSiteAdapter:
    LABEL = "Public job listings (free)"
    SECRET_LABEL = ""
    CONFIG: ClassVar[type[AdapterConfig]] = PublicSiteConfig

    def __init__(
        self, config: PublicSiteConfig, secret: str | None, cursor: dict[str, Any]
    ) -> None:
        self._config = config
        self._reader = PoliteSession()

    def fetch(self, since: Any) -> FetchResult:
        postings: list[FetchedPosting] = []
        seen: set[str] = set()
        for listing in self._config.urls:
            for address, title in _titled_links(self._reader.get(listing), listing):
                if address in seen or len(postings) >= MAX_POSTINGS:
                    continue
                seen.add(address)
                postings.append(
                    FetchedPosting(
                        external_id=address,
                        title=title,
                        body=_page_text(self._reader.get(address)),
                        url=address,
                        sender_name=urlsplit(listing).hostname,
                    )
                )
        return FetchResult(
            postings=postings, details={"path": "public_site", "listings": len(self._config.urls)}
        )

    def health_check(self) -> str:
        listing = self._config.urls[0]
        found = _titled_links(self._reader.get(listing), listing)
        return f"Read {urlsplit(listing).hostname}: {len(found)} posting links found."
