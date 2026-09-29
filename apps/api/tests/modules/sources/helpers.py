"""Fakes and builders for requirement source tests: a mailbox, the jobs-data providers, and
sources created through the API."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.modules.integrations.errors import (
    CredentialsRejectedError,
    IntegrationError,
    ServiceUnavailableError,
)
from app.modules.integrations.imap_mailbox import MailboxMessage
from tests.modules.sources import vendor_emails
from tests.support import API, Account

MAILBOX = "bench@agency.example.com"


@dataclass
class FakeMailbox:
    """A folder with UID-numbered messages. `error` makes every connection fail."""

    messages: dict[int, bytes] = field(default_factory=dict)
    uidvalidity: int = 1
    error: IntegrationError | None = None
    connections: list[dict[str, Any]] = field(default_factory=list)
    searches: list[str] = field(default_factory=list)

    def add(self, raw: bytes) -> int:
        uid = max(self.messages, default=0) + 1
        self.messages[uid] = raw
        return uid

    def load_fixtures(self) -> None:
        for index, case in enumerate(vendor_emails.CASES):
            self.add(vendor_emails.build(case, index, to=MAILBOX))

    def message_count(self) -> int:
        return len(self.messages)

    def uids_after(self, uid: int) -> list[int]:
        self.searches.append(f"after {uid}")
        return [found for found in sorted(self.messages) if found > uid]

    def uids_since(self, day: date) -> list[int]:
        self.searches.append(f"since {day.isoformat()}")
        return sorted(self.messages)

    def fetch(self, uids: list[int]) -> list[MailboxMessage]:
        return [MailboxMessage(uid, self.messages[uid]) for uid in uids if uid in self.messages]


@dataclass
class FakeApify:
    """Canned actor results per search query; records every call."""

    items: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    error: IntegrationError | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)
    tokens: list[str] = field(default_factory=list)

    def run_actor(
        self, actor_id: str, run_input: dict[str, Any], *, max_items: int
    ) -> list[dict[str, Any]]:
        self.calls.append({"actor": actor_id, "input": run_input, "max_items": max_items})
        if self.error:
            raise self.error
        return self.items.get(run_input["query"], [])[:max_items]

    def check(self) -> str:
        if self.error:
            raise self.error
        return "bench-team"

    def actor(self, actor_id: str) -> str:
        return "Dice Jobs Scraper"


@dataclass
class FakeTheirStack:
    items: list[dict[str, Any]] = field(default_factory=list)
    error: IntegrationError | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def search_jobs(self, filters: dict[str, Any], *, limit: int) -> list[dict[str, Any]]:
        self.calls.append({"filters": filters, "limit": limit})
        if self.error:
            raise self.error
        return self.items[:limit]


@dataclass
class Providers:
    """Every fake the tests can configure, keyed like the real clients."""

    mailboxes: dict[str, FakeMailbox] = field(default_factory=dict)
    apify: FakeApify = field(default_factory=FakeApify)
    theirstack: FakeTheirStack = field(default_factory=FakeTheirStack)
    options: list[dict[str, Any]] = field(default_factory=list)

    def mailbox(self, username: str = MAILBOX) -> FakeMailbox:
        return self.mailboxes.setdefault(username, FakeMailbox())


def _connect(providers: Providers) -> Callable[..., Any]:
    @contextmanager
    def connect(
        host: str, port: int, username: str, password: str, folder: str, **options: Any
    ) -> Iterator[FakeMailbox]:
        box = providers.mailbox(username)
        box.connections.append({"host": host, "password": password, "folder": folder, **options})
        if box.error:
            raise box.error
        if password != "app-password":
            raise CredentialsRejectedError("The mail server rejected the username or password.")
        yield box

    return connect


@pytest.fixture
def providers(monkeypatch: pytest.MonkeyPatch) -> Providers:
    fakes = Providers()
    monkeypatch.setattr("app.modules.integrations.imap_mailbox.connect", _connect(fakes))

    def apify(token: str, **options: Any) -> FakeApify:
        fakes.apify.tokens.append(token)
        fakes.options.append(options)
        return fakes.apify

    def theirstack(token: str, **options: Any) -> FakeTheirStack:
        fakes.options.append(options)
        return fakes.theirstack

    monkeypatch.setattr("app.modules.integrations.job_data.apify", apify)
    monkeypatch.setattr("app.modules.integrations.job_data.theirstack", theirstack)
    return fakes


UNAVAILABLE = ServiceUnavailableError("Couldn't reach the mail server (TimeoutError).")


def email_source(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Vendor inbox",
        "adapter": "email_inbox",
        "provider": "imap",
        "config": {"host": "imap.gmail.com", "username": MAILBOX},
        "secret": "app-password",
    }
    return body | overrides


def dice_source(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Dice",
        "adapter": "dice",
        "provider": "apify",
        "config": {"keywords": ["Java Developer"]},
        "secret": "apify-token",
    }
    return body | overrides


def create_source(client: TestClient, account: Account, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"{API}/sources", json=body, headers=account.headers)
    assert response.status_code == 201, response.text
    return response.json()


def run_now(client: TestClient, account: Account, source_id: str) -> None:
    response = client.post(f"{API}/sources/{source_id}/run", headers=account.headers)
    assert response.status_code == 202, response.text


def get_source(client: TestClient, account: Account, source_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/sources/{source_id}", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def postings(client: TestClient, account: Account, **params: Any) -> dict[str, Any]:
    response = client.get(
        f"{API}/raw-postings", params={"limit": 100, **params}, headers=account.headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def dice_item(job_id: str, title: str, **overrides: Any) -> dict[str, Any]:
    item = {
        "id": job_id,
        "url": f"https://www.dice.com/job-detail/{job_id}",
        "jobTitle": title,
        "company": "Prime Vendor Inc",
        "location": "Dallas, TX",
        "employment_type": "THIRD_PARTY",
        "salary_raw": "$60 - $65/hr",
        "posted_date": "2026-09-29T10:00:00Z",
        "description": f"<p>{title} needed.</p><ul><li>Java 17</li><li>C2C only</li></ul>",
        "skills": ["Java", "Spring"],
    }
    return item | overrides
