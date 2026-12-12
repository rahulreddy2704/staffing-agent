import pytest

from app.core.config import get_settings
from tests.modules.sources.helpers import providers  # noqa: F401  (a fixture)


@pytest.fixture
def allowlist(monkeypatch: pytest.MonkeyPatch):
    """Set APIFY_DICE_ALLOWED_AGENCY_IDS for one test (ADR 029). Dice is refused by default."""

    def allow(value: str) -> None:
        monkeypatch.setenv("APIFY_DICE_ALLOWED_AGENCY_IDS", value)
        get_settings.cache_clear()

    yield allow
    monkeypatch.undo()  # before clearing, so the next get_settings() sees no override
    get_settings.cache_clear()
