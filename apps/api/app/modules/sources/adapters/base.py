"""The SourceAdapter interface every requirement source implements (CLAUDE.md rule 16).

An adapter turns one source's settings into postings. It does no database work: the runner
(sources/runner.py) stores what `fetch` returns, skips exact repeats and records the run.
Network calls live in app/modules/integrations/; adapters map their results.
"""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict


class SourceConfigError(Exception):
    """The source's settings can't work (no keywords, no password). Fix them to go on."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AdapterConfig(BaseModel):
    """Base for each adapter's settings, stored in sources.config (never credentials)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


@dataclass(frozen=True, slots=True)
class FetchedPosting:
    """A requirement as the source delivered it (stored as a raw_postings row)."""

    external_id: str
    body: str
    title: str | None = None
    company: str | None = None
    location_text: str | None = None
    url: str | None = None
    posted_at: datetime | None = None
    source_message_id: str | None = None
    sender_email: str | None = None
    sender_name: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def content_hash(self) -> str:
        """Same title, same poster and same text: an exact repeat, stored once."""
        parts = [self.title or "", self.sender_email or self.company or "", self.body]
        normalized = "\n".join(re.sub(r"\s+", " ", part).strip().lower() for part in parts)
        return hashlib.sha256(normalized.encode()).hexdigest()


@dataclass
class FetchResult:
    postings: list[FetchedPosting]
    # The adapter's state for the next run (e.g. the last mailbox UID read).
    cursor: dict[str, Any] = field(default_factory=dict)
    # Items read but not stored (auto-replies, bounces, empty messages).
    skipped: int = 0
    # Notes for the run record, e.g. how many emails were split.
    details: dict[str, Any] = field(default_factory=dict)
    # The original messages, keyed by Message-ID, kept in file storage.
    originals: dict[str, bytes] = field(default_factory=dict)


class SourceAdapter(Protocol):
    """fetch(since) returns what's new since the last successful run; health_check() tries
    the connection and says what it found, raising IntegrationError or SourceConfigError."""

    LABEL: ClassVar[str]
    SECRET_LABEL: ClassVar[str]
    CONFIG: ClassVar[type[AdapterConfig]]

    def fetch(self, since: datetime | None) -> FetchResult: ...

    def health_check(self) -> str: ...
