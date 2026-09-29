"""Job-board postings through TheirStack, a licensed jobs feed. Each board adapter (Indeed,
LinkedIn) limits the search to postings whose URL is on its domain.

Searches match job titles. With "C2C roles only" on, the description must mention C2C, corp
to corp or third party. TheirStack charges a credit per posting returned, so each search is
capped.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any, ClassVar

from pydantic import Field

from app.modules.integrations import job_data
from app.modules.sources.adapters.base import FetchedPosting, FetchResult
from app.modules.sources.adapters.boards import (
    QUICK,
    BoardConfig,
    body_of,
    posted,
    require_key,
    short,
    text_of,
    web_url,
    window_days,
)

C2C_PATTERNS = [r"\bc2c\b", r"corp(oration)?[\s-]*to[\s-]*corp", r"third[\s-]*party"]
KEEP = ("employment_statuses", "salary_string", "remote", "hybrid", "seniority", "url", "final_url")


class TheirStackConfig(BoardConfig):
    country_code: Annotated[
        str, Field(min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$", title="Country code")
    ] = "US"
    c2c_only: Annotated[bool, Field(title="C2C roles only (description mentions C2C)")] = True


class TheirStackBoard:
    DOMAIN: ClassVar[str]
    LABEL: ClassVar[str]
    SECRET_LABEL = "TheirStack API key"
    CONFIG = TheirStackConfig

    def __init__(
        self,
        config: TheirStackConfig,
        secret: str | None,
        cursor: dict[str, Any],
        *,
        client: Callable[..., job_data.TheirStackClient] | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.config = config
        self._secret = secret
        # Looked up here, not as a default argument, so tests can replace the client.
        self._client = client or job_data.theirstack
        self._now = now

    def _filters(self, keywords: str, days: int) -> dict[str, Any]:
        filters: dict[str, Any] = {
            "job_title_or": [keywords],
            "posted_at_max_age_days": days,
            "job_country_code_or": [self.config.country_code.upper()],
            "url_domain_or": [self.DOMAIN],
        }
        if self.config.c2c_only:
            filters["job_description_pattern_or"] = C2C_PATTERNS
        return filters

    def health_check(self) -> str:
        api = self._client(require_key(self._secret, "TheirStack"), **QUICK)
        found = api.search_jobs(self._filters(self.config.keywords[0], 1), limit=1)
        today = "a posting" if found else "no postings"
        return f"Connected to TheirStack: {today} for {self.config.keywords[0]!r} today."

    def fetch(self, since: datetime | None) -> FetchResult:
        api = self._client(require_key(self._secret, "TheirStack"))
        days = window_days(self.config, since, self._now())
        result = FetchResult(postings=[])
        searches = []
        for keywords in self.config.keywords:
            items = api.search_jobs(
                self._filters(keywords, days), limit=self.config.max_results_per_search
            )
            kept = [p for p in map(self._posting, items) if p is not None]
            result.skipped += len(items) - len(kept)
            result.postings.extend(kept)
            searches.append({"keywords": keywords, "results": len(items)})
        result.details = {"searches": searches, "posted_within_days": days}
        return result

    def _posting(self, item: dict[str, Any]) -> FetchedPosting | None:
        title = short(item.get("job_title"), 300)
        external_id = short(str(item["id"]) if item.get("id") is not None else None, 500)
        if not title or not external_id:
            return None
        company = short(item.get("company") or item.get("company_object"), 200)
        location = short(item.get("long_location") or item.get("location"), 200)
        return FetchedPosting(
            external_id=external_id,
            body=body_of(text_of(item.get("description")), title, company, location),
            title=title,
            company=company,
            location_text=location,
            url=web_url(item.get("source_url") or item.get("url") or item.get("final_url")),
            posted_at=posted(item.get("date_posted")),
            raw={key: item[key] for key in KEEP if item.get(key) not in (None, "", [])},
        )
