import pytest

from tests.fakes import FakeLLM


@pytest.fixture(autouse=True)
def _tailoring_llm(llm: FakeLLM, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tailoring uses the same fake LLM as parsing and ranking (tests/conftest.py)."""
    monkeypatch.setattr("app.modules.preparation.tailoring.get_llm", lambda: llm)
