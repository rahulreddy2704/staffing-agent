"""Fakes for the vendor wrappers, so no test reaches a paid API (the developer's .env may hold
real keys). tests/conftest.py installs them for every test."""

import hashlib
import math
import re
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from app.ai.embeddings import EMBEDDING_DIMENSIONS
from app.ai.llm import LLMNotConfiguredError, LLMResult, LLMUsage


class FakeLLM:
    """Stands in for LLMClient. Set `handler(text) -> output or exception` to answer calls."""

    model = "fake-claude"

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.handler: Callable[[str], Any] | None = None

    def structured(self, schema: type[BaseModel], messages: Any, **options: Any) -> LLMResult:
        text = messages if isinstance(messages, str) else str(messages)
        self.calls.append({"schema": schema, "text": text, **options})
        if self.handler is None:
            raise LLMNotConfiguredError("the test didn't configure a fake LLM response")
        output = self.handler(text)
        if isinstance(output, Exception):
            raise output
        return LLMResult(output, self.model, LLMUsage(100, 50), 5, "req_fake")


class FakeEmbedder:
    """Deterministic bag-of-words vectors: texts sharing words are similar, so vector search
    behaves sensibly in tests. Records every call."""

    model = "fake-embed-1"

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.error: Exception | None = None

    def embed(self, texts: list[str], *, input_type: str) -> list[list[float]]:
        self.calls.append(list(texts))
        if self.error is not None:
            raise self.error
        return [self.vector(text) for text in texts]

    @staticmethod
    def vector(text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSIONS
        vector[0] = 0.1  # never all zeros (cosine distance is undefined for a zero vector)
        for word in re.findall(r"[a-z0-9+#]+", text.lower()):
            index = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big")
            vector[1 + index % (EMBEDDING_DIMENSIONS - 1)] += 1.0
        norm = math.sqrt(sum(v * v for v in vector))
        return [v / norm for v in vector]
