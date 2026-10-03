import pytest

from tests.modules.outreach.conftest import clock, sent, sms_webhook  # noqa: F401
from tests.modules.outreach.helpers import Clock


@pytest.fixture(autouse=True)
def prescreen_clock(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> Clock:  # noqa: F811
    """Pre-screen time follows outreach's fixed clock, so tests can move it (expiry)."""
    for module in ("chat", "links"):
        monkeypatch.setattr(f"app.modules.prescreen.{module}._now", lambda: clock.now)
    return clock
