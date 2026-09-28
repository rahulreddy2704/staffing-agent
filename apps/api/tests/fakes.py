"""Fakes for the vendor wrappers, so no test reaches a paid API (the developer's .env may hold
real keys). tests/conftest.py installs them for every test."""

import hashlib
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
    """Deterministic unit-length-ish vectors derived from the text; records every call."""

    model = "fake-embed-1"

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str], *, input_type: str) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self.vector(text) for text in texts]

    @staticmethod
    def vector(text: str) -> list[float]:
        seed = hashlib.sha256(text.encode()).digest()
        return [((seed[i % 32] + i) % 256) / 255 for i in range(EMBEDDING_DIMENSIONS)]
