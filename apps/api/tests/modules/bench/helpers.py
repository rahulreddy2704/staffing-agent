"""Builders for bench tests: candidates (reused from the matching tests) put on the bench
through the API, and small API wrappers."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.modules.matching.helpers import add_candidate
from tests.support import API, Account

__all__ = ["add_candidate", "bench", "days_ago", "list_bench", "patch", "put_on_bench", "today"]


def today() -> date:
    return datetime.now(UTC).date()


def days_ago(days: int) -> str:
    return (today() - timedelta(days=days)).isoformat()


def patch(client: TestClient, account: Account, candidate_id: str, **body: Any) -> Any:
    return client.patch(f"{API}/candidates/{candidate_id}", json=body, headers=account.headers)


def put_on_bench(client: TestClient, account: Account, candidate_id: str, **fields: Any) -> dict:
    response = patch(client, account, candidate_id, is_bench=True, **fields)
    assert response.status_code == 200, response.text
    return response.json()


def list_bench(client: TestClient, account: Account, **params: Any) -> dict[str, Any]:
    response = client.get(f"{API}/bench", params=params, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def bench(client: TestClient, account: Account, **body: Any) -> Any:
    return client.post(f"{API}/bench/actions", json=body, headers=account.headers)
