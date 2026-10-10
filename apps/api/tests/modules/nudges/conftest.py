from datetime import UTC, datetime

import pytest

from tests.modules.outreach.conftest import sent, sms_webhook  # noqa: F401
from tests.modules.outreach.helpers import Clock

OUTREACH_CLOCKS = ("compliance", "sending", "batches", "delivery", "inbound", "inbox", "service")
NUDGE_CLOCKS = ("engine", "actions", "rules")
PRESCREEN_CLOCKS = ("chat", "links")


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """One clock for outreach, pre-screens and nudges, fixed at 17:00 UTC today (inside quiet
    hours' window in every US zone). Tests move it with `clock.now += timedelta(...)`."""
    fixed = Clock(datetime.now(UTC).replace(hour=17, minute=0, second=0, microsecond=0))
    for module in OUTREACH_CLOCKS:
        monkeypatch.setattr(f"app.modules.outreach.{module}._now", lambda: fixed.now)
    for module in NUDGE_CLOCKS:
        monkeypatch.setattr(f"app.modules.nudges.{module}._now", lambda: fixed.now)
    for module in PRESCREEN_CLOCKS:
        monkeypatch.setattr(f"app.modules.prescreen.{module}._now", lambda: fixed.now)
    return fixed
