"""The Voyage embeddings wrapper, against a mocked HTTP transport (no network, no key)."""

import json

import httpx
import pytest

from app.ai.embeddings import (
    EMBEDDING_DIMENSIONS,
    EmbeddingRequestError,
    EmbeddingsUnavailableError,
    VoyageEmbedder,
    get_embedder,
)
from app.core.config import Settings


def voyage(handler) -> VoyageEmbedder:
    return VoyageEmbedder(
        "vk-test", "voyage-4", client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def ok(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    data = [
        {"object": "embedding", "embedding": [float(i)] * EMBEDDING_DIMENSIONS, "index": i}
        for i in range(len(body["input"]))
    ]
    return httpx.Response(200, json={"data": list(reversed(data)), "usage": {"total_tokens": 7}})


def test_documents_are_embedded_in_order_with_the_right_request():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return ok(request)

    vectors = voyage(handler).embed(["a", "b", "c"], input_type="document")
    assert [v[0] for v in vectors] == [0.0, 1.0, 2.0]
    body = json.loads(requests[0].content)
    assert body == {
        "input": ["a", "b", "c"],
        "model": "voyage-4",
        "input_type": "document",
        "output_dimension": EMBEDDING_DIMENSIONS,
    }
    assert requests[0].headers["authorization"] == "Bearer vk-test"


def test_large_inputs_are_sent_in_batches():
    sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sizes.append(len(json.loads(request.content)["input"]))
        return ok(request)

    vectors = voyage(handler).embed([str(i) for i in range(130)], input_type="document")
    assert sizes == [64, 64, 2]
    assert len(vectors) == 130


@pytest.mark.parametrize(
    "status,error",
    [
        (429, EmbeddingsUnavailableError),
        (503, EmbeddingsUnavailableError),
        (401, EmbeddingRequestError),
    ],
)
def test_http_errors_map_to_retryable_or_not(status, error):
    with pytest.raises(error):
        voyage(lambda request: httpx.Response(status)).embed(["a"], input_type="query")


def test_network_errors_are_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow")

    with pytest.raises(EmbeddingsUnavailableError):
        voyage(handler).embed(["a"], input_type="document")


def test_vectors_of_the_wrong_size_are_rejected():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2], "index": 0}]})

    with pytest.raises(EmbeddingRequestError):
        voyage(handler).embed(["a"], input_type="document")


def test_without_a_key_there_is_no_embedder(monkeypatch):
    settings = Settings(_env_file=None, environment="test")
    monkeypatch.setattr("app.ai.embeddings.get_settings", lambda: settings)
    assert get_embedder() is None

    settings = Settings(
        _env_file=None,
        environment="test",
        voyage_api_key="vk-test",
        embedding_model="voyage-4-lite",
    )
    embedder = get_embedder()
    assert embedder is not None and embedder.model == "voyage-4-lite"
