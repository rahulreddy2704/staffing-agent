"""Shared pieces of the job-board adapters (Dice, Indeed, LinkedIn): settings and parsing."""

import math
from datetime import UTC, date, datetime
from typing import Annotated, Any

from pydantic import Field, StringConstraints, model_validator

from app.modules.integrations.inbound_email import html_to_text
from app.modules.sources.adapters.base import AdapterConfig, SourceConfigError

MAX_BODY = 60_000
# Each search is a paid provider call, so a run makes at most this many.
MAX_SEARCHES = 10
# A connection test runs inside a request: one try, a short timeout.
QUICK = {"attempts": 1, "timeout": 15.0}

Search = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


class BoardConfig(AdapterConfig):
    keywords: Annotated[
        list[Search],
        Field(
            max_length=MAX_SEARCHES,
            title="Searches",
            description="One search per line, e.g. Java Developer. Each is a separate query.",
        ),
    ] = []
    bench_searches: Annotated[
        bool,
        Field(
            title="Also search for the bench's roles",
            description="Adds the titles of consultants on the bench or being marketed, "
            f"most common first (at most {MAX_SEARCHES} searches in all).",
        ),
    ] = False
    posted_within_days: Annotated[int, Field(ge=1, le=14, title="Posted within (days)")] = 1
    max_results_per_search: Annotated[int, Field(ge=1, le=100, title="Most results per search")] = (
        25
    )

    @model_validator(mode="after")
    def _something_to_search(self) -> "BoardConfig":
        if not self.keywords and not self.bench_searches:
            raise ValueError("add at least one search, or turn on the bench's roles")
        return self


def window_days(config: BoardConfig, since: datetime | None, now: datetime) -> int:
    """How far back to search: the configured window, or longer when runs were missed."""
    if since is None:
        return config.posted_within_days
    missed = math.ceil((now - since).total_seconds() / 86_400)
    return max(config.posted_within_days, min(missed, 14))


def text_of(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return html_to_text(value) if "<" in value and ">" in value else value.strip()


def short(value: Any, length: int) -> str | None:
    if isinstance(value, dict):
        value = value.get("name")
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:length]


def web_url(value: Any) -> str | None:
    """A posting link, only if it is http(s): providers' data isn't trusted to be a URL."""
    url = short(value, 2000)
    return url if url and url.lower().startswith(("https://", "http://")) else None


def posted(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        if len(value) == 10:
            return datetime.combine(date.fromisoformat(value), datetime.min.time(), UTC)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def body_of(description: str, title: str, company: str | None, location: str | None) -> str:
    """The posting text; a listing without a description still gets its headline."""
    if description:
        return description[:MAX_BODY]
    return "\n".join(part for part in (title, company, location) if part)


def require_key(secret: str | None, provider: str) -> str:
    if not secret:
        raise SourceConfigError(f"Add the {provider} API key first.")
    return secret
