"""The single entry point for text embeddings (Voyage AI).

- Vectors are EMBEDDING_DIMENSIONS long, the size of the pgvector columns. Changing the model
  to one with another size needs a migration.
- Documents and queries are embedded differently (`input_type`), as Voyage recommends.
- Every call logs the model, the number of texts, token usage and latency, never the text.
- Without VOYAGE_API_KEY, get_embedder() returns None and callers skip embedding.
"""

import logging
import time
from functools import lru_cache
from typing import Literal, Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

EMBEDDING_DIMENSIONS = 1024
BATCH_SIZE = 64
InputType = Literal["document", "query"]


class EmbeddingError(Exception):
    pass


class EmbeddingsUnavailableError(EmbeddingError):
    """Rate limited, overloaded, timed out or unreachable. Try later."""


class EmbeddingRequestError(EmbeddingError):
    """The provider rejected the request (bad key, bad input). Retrying won't help."""


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str], *, input_type: InputType) -> list[list[float]]: ...


class VoyageEmbedder:
    API_URL = "https://api.voyageai.com/v1/embeddings"

    def __init__(self, api_key: str, model: str, *, client: httpx.Client | None = None) -> None:
        self.model = model
        self._api_key = api_key
        self._client = client

    def embed(self, texts: list[str], *, input_type: InputType) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            vectors.extend(self._embed_batch(texts[start : start + BATCH_SIZE], input_type))
        return vectors

    def _embed_batch(self, texts: list[str], input_type: InputType) -> list[list[float]]:
        payload = {
            "input": texts,
            "model": self.model,
            "input_type": input_type,
            "output_dimension": EMBEDDING_DIMENSIONS,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        started = time.perf_counter()
        try:
            if self._client is not None:
                response = self._client.post(self.API_URL, json=payload, headers=headers)
            else:
                with httpx.Client(timeout=30.0) as client:
                    response = client.post(self.API_URL, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise EmbeddingsUnavailableError(
                f"Voyage request failed: {type(exc).__name__}"
            ) from exc
        latency_ms = round((time.perf_counter() - started) * 1000)

        if response.status_code == 429 or response.status_code >= 500:
            raise EmbeddingsUnavailableError(f"Voyage returned {response.status_code}")
        if response.status_code >= 400:
            raise EmbeddingRequestError(f"Voyage rejected the request ({response.status_code})")
        body = response.json()
        data = sorted(body["data"], key=lambda item: item["index"])
        vectors = [item["embedding"] for item in data]
        if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIMENSIONS for v in vectors):
            raise EmbeddingRequestError("Voyage returned vectors of the wrong count or size")
        logger.info(
            "embeddings call model=%s input_type=%s texts=%d total_tokens=%s latency_ms=%d",
            self.model,
            input_type,
            len(texts),
            body.get("usage", {}).get("total_tokens"),
            latency_ms,
        )
        return vectors


@lru_cache
def _voyage(api_key: str, model: str) -> VoyageEmbedder:
    return VoyageEmbedder(api_key, model)


def get_embedder() -> Embedder | None:
    """The configured embedder, or None when embeddings aren't set up (no VOYAGE_API_KEY)."""
    settings = get_settings()
    if settings.voyage_api_key is None:
        return None
    return _voyage(settings.voyage_api_key.get_secret_value(), settings.embedding_model)
