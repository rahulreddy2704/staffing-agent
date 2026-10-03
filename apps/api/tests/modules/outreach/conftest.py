from collections.abc import Callable
from datetime import UTC, datetime

import pytest

from app.modules.integrations.email_sender import EmailMessage
from app.modules.integrations.sms_sender import SmsMessage
from tests.modules.outreach.helpers import SMS_SECRET, Clock, Outbox


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Outreach time, fixed at 17:00 UTC today: inside quiet hours' window in every US zone."""
    fixed = Clock(datetime.now(UTC).replace(hour=17, minute=0, second=0, microsecond=0))
    for module in ("compliance", "sending", "batches", "delivery", "inbound", "inbox", "service"):
        monkeypatch.setattr(f"app.modules.outreach.{module}._now", lambda: fixed.now)
    return fixed


@pytest.fixture(autouse=True)
def sent(monkeypatch: pytest.MonkeyPatch) -> Outbox:
    """Captures texts and outreach emails instead of sending them."""
    box = Outbox()

    class Sms:
        def send(self, message: SmsMessage) -> str:
            if box.sms_error is not None:
                raise box.sms_error
            box.sms.append(message)
            return f"SM{len(box.sms):030d}"

    class Email:
        def send(self, message: EmailMessage) -> str:
            box.email.append(message)
            return f"email-{len(box.email)}"

    monkeypatch.setattr("app.modules.outreach.delivery.get_sms_sender", lambda: Sms())
    monkeypatch.setattr("app.modules.outreach.delivery.get_email_sender", lambda: Email())
    monkeypatch.setattr("app.modules.outreach.delivery.RETRY_DELAYS", (0.0, 0.0))
    return box


@pytest.fixture(autouse=True)
def sms_webhook(configure: Callable[..., object]) -> None:
    configure(inbound_sms_secret=SMS_SECRET)
