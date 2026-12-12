"""Dice postings through an Apify scraper actor (Dice has no licensed jobs feed).

Dice's "Third Party" employment type is how Dice marks corp-to-corp roles, so it is on by
default. The default actor is sian.agency/dice-jobs-scraper; another actor works if it takes
the same input. Results are paid per item, so each search is capped.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import Field, field_validator

from app.core.config import get_settings
from app.modules.integrations import job_data
from app.modules.sources.adapters.base import FetchedPosting, FetchResult, SourceConfigError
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

DEFAULT_ACTOR = "sian.agency~dice-jobs-scraper"
# The actor's postedDate choices, by days.
POSTED_BUCKETS = ((1, "ONE"), (3, "THREE"), (7, "SEVEN"), (14, "FOURTEEN"))
KEEP = (
    "employment_type", "employer_type", "salary_raw", "is_remote", "easy_apply", "skills",
    "valid_through", "modified_date", "city", "state",
)  # fmt: skip


class DiceConfig(BoardConfig):
    location: Annotated[str, Field(max_length=100, title="Location")] = "United States"
    third_party_only: Annotated[bool, Field(title="Third-party (C2C) roles only")] = True
    remote_only: Annotated[bool, Field(title="Remote roles only")] = False
    actor_id: Annotated[
        str,
        Field(
            min_length=3,
            max_length=120,
            pattern=r"^[A-Za-z0-9._-]+[~/][A-Za-z0-9._-]+$",
            title="Apify actor",
        ),
    ] = DEFAULT_ACTOR

    @field_validator("actor_id")
    @classmethod
    def _api_form(cls, value: str) -> str:
        return value.replace("/", "~")  # the API addresses actors as username~name


def _bucket(days: int) -> str:
    return next((name for limit, name in POSTED_BUCKETS if days <= limit), "FOURTEEN")


def check_allowed(agency_id: uuid.UUID) -> None:
    """ADR 029: refuse Dice for any agency not in APIFY_DICE_ALLOWED_AGENCY_IDS.

    The runner calls this before every Dice fetch, so the refusal is recorded as a failed run.
    """
    if agency_id not in get_settings().apify_dice_allowed_agency_ids:
        raise SourceConfigError(
            "Dice searches aren't enabled for this agency. Ask StaffPilot support to enable them."
        )


class DiceAdapter:
    LABEL = "Dice (through Apify)"
    SECRET_LABEL = "Apify API token"
    CONFIG = DiceConfig

    def __init__(
        self,
        config: DiceConfig,
        secret: str | None,
        cursor: dict[str, Any],
        *,
        client: Callable[..., job_data.ApifyClient] | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.config = config
        self._secret = secret
        # Looked up here, not as a default argument, so tests can replace the client.
        self._client = client or job_data.apify
        self._now = now

    def _api(self) -> job_data.ApifyClient:
        return self._client(require_key(self._secret, "Apify"))

    def health_check(self) -> str:
        api = self._client(require_key(self._secret, "Apify"), **QUICK)
        account = api.check()
        actor = api.actor(self.config.actor_id)
        return f"Connected to Apify as {account}. Actor found: {actor}."

    def _input(self, keywords: str, days: int) -> dict[str, Any]:
        c = self.config
        return {
            "searchMode": "byQuery",
            "scrapeMode": "detail",
            "query": keywords,
            "location": c.location,
            "sort": "date",
            "postedDate": _bucket(days),
            "employmentType": "THIRD_PARTY" if c.third_party_only else "",
            "isRemote": c.remote_only,
            "maxResults": c.max_results_per_search,
        }

    def fetch(self, since: datetime | None) -> FetchResult:
        api = self._api()
        days = window_days(self.config, since, self._now())
        result = FetchResult(postings=[])
        searches = []
        for keywords in self.config.keywords:
            items = api.run_actor(
                self.config.actor_id,
                self._input(keywords, days),
                max_items=self.config.max_results_per_search,
            )
            kept = [p for p in map(self._posting, items) if p is not None]
            result.skipped += len(items) - len(kept)
            result.postings.extend(kept)
            searches.append({"keywords": keywords, "results": len(items)})
        result.details = {"searches": searches, "posted_within_days": days}
        return result

    def _posting(self, item: dict[str, Any]) -> FetchedPosting | None:
        title = short(item.get("jobTitle") or item.get("title"), 300)
        url = web_url(item.get("url"))
        external_id = short(item.get("id") or item.get("guid") or item.get("url"), 500)
        if not title or not external_id:
            return None
        company = short(item.get("company"), 200)
        location = short(item.get("location"), 200)
        description = text_of(item.get("description")) or text_of(item.get("summary"))
        return FetchedPosting(
            external_id=external_id,
            body=body_of(description, title, company, location),
            title=title,
            company=company,
            location_text=location,
            url=url,
            posted_at=posted(item.get("posted_date") or item.get("postedDate")),
            raw={key: item[key] for key in KEEP if item.get(key) not in (None, "", [])},
        )
