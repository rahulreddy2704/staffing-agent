"""The scheduling module's clock. Every module reads time through `clock.now()`, so a test can
move it (monkeypatch `app.modules.scheduling.clock.now`) to see reminders fire at 24 and 1 hours."""

from datetime import UTC, datetime


def now() -> datetime:
    return datetime.now(UTC)
