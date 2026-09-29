"""The Apify and TheirStack clients against a mock transport: request shape, retries with
backoff, and which errors are retried."""

import json

import httpx
import pytest

from app.modules.integrations.errors import (
    CredentialsRejectedError,
    RequestRejectedError,
    ServiceUnavailableError,
)
from app.modules.integrations.job_data import ApifyClient, TheirStackClient


def _client(*responses: httpx.Response, seen: list[httpx.Request]) -> httpx.Client:
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return queue.pop(0)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_apify_runs_the_actor_and_caps_what_it_returns():
    seen: list[httpx.Request] = []
    items = [{"id": str(n)} for n in range(5)]
    api = ApifyClient("token-1", client=_client(httpx.Response(201, json=items), seen=seen))
    result = api.run_actor("sian.agency~dice-jobs-scraper", {"query": "Java"}, max_items=3)
    assert result == items[:3]
    request = seen[0]
    assert request.url.path == "/v2/acts/sian.agency~dice-jobs-scraper/run-sync-get-dataset-items"
    assert request.url.params["maxItems"] == "3"
    assert request.headers["Authorization"] == "Bearer token-1"
    assert json.loads(request.content) == {"query": "Java"}


def test_rate_limits_and_server_errors_are_retried_with_backoff():
    seen: list[httpx.Request] = []
    waits: list[float] = []
    responses = (
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(503),
        httpx.Response(200, json={"data": {"username": "bench"}}),
    )
    api = ApifyClient("t", client=_client(*responses, seen=seen), sleep=waits.append)
    assert api.check() == "bench"
    assert waits == [7.0, 6.0] and len(seen) == 3


def test_retries_give_up_as_unavailable():
    seen: list[httpx.Request] = []
    api = ApifyClient(
        "t", client=_client(*[httpx.Response(502)] * 3, seen=seen), sleep=lambda _: None
    )
    with pytest.raises(ServiceUnavailableError, match="next run"):
        api.check()
    one_try = ApifyClient(
        "t", client=_client(httpx.Response(502), seen=seen), sleep=lambda _: None, attempts=1
    )
    with pytest.raises(ServiceUnavailableError):
        one_try.check()


def test_a_refused_key_or_request_is_not_retried():
    seen: list[httpx.Request] = []
    api = ApifyClient("bad", client=_client(httpx.Response(401), seen=seen))
    with pytest.raises(CredentialsRejectedError, match="API key"):
        api.check()
    bad_input = httpx.Response(400, json={"error": {"message": "Input is not valid"}})
    api = ApifyClient("t", client=_client(bad_input, seen=seen))
    with pytest.raises(RequestRejectedError, match="Input is not valid"):
        api.run_actor("a~b", {}, max_items=1)
    assert len(seen) == 2


def test_theirstack_searches_with_the_filters_and_a_limit():
    seen: list[httpx.Request] = []
    body = {"data": [{"id": 1, "job_title": "Java Developer"}], "metadata": {}}
    api = TheirStackClient("key", client=_client(httpx.Response(200, json=body), seen=seen))
    assert api.search_jobs({"job_title_or": ["Java"]}, limit=10) == body["data"]
    sent = json.loads(seen[0].content)
    assert seen[0].url.path == "/v1/jobs/search"
    assert sent == {
        "page": 0,
        "limit": 10,
        "include_total_results": False,
        "job_title_or": ["Java"],
    }


def test_an_unexpected_response_shape_is_refused():
    seen: list[httpx.Request] = []
    api = TheirStackClient("key", client=_client(httpx.Response(200, json=[1, 2]), seen=seen))
    with pytest.raises(RequestRejectedError):
        api.search_jobs({}, limit=1)
