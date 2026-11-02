from types import SimpleNamespace

from app.core import alerts
from app.modules.auth import tasks as auth_tasks


def _record_sends(monkeypatch, address: str | None):
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        alerts, "get_settings", lambda: SimpleNamespace(security_alert_email=address)
    )
    monkeypatch.setattr(
        auth_tasks.send_security_alert, "delay", lambda subject, body: sent.append((subject, body))
    )
    return sent


def test_an_alert_is_not_mailed_when_no_address_is_set(monkeypatch):
    sent = _record_sends(monkeypatch, None)

    alerts.security_alert("k", "Something happened", "details")

    assert sent == []


def test_an_alert_is_mailed_once_a_minute_per_key(monkeypatch):
    sent = _record_sends(monkeypatch, "ops@example.com")

    alerts.security_alert("login-throttle:abc", "Burst", "first")
    alerts.security_alert("login-throttle:abc", "Burst", "repeat")  # same key, same minute
    alerts.security_alert("login-throttle:def", "Burst", "other account")

    assert [body for _, body in sent] == ["first", "other account"]


def test_the_alert_task_mails_the_configured_address(monkeypatch):
    mailed = []

    class FakeSender:
        def send(self, message):
            mailed.append(message)

    monkeypatch.setattr(
        auth_tasks, "get_settings", lambda: SimpleNamespace(security_alert_email="ops@example.com")
    )
    monkeypatch.setattr(auth_tasks, "get_email_sender", lambda: FakeSender())

    auth_tasks.send_security_alert.run("Stripe webhook refused", "forged event")

    (message,) = mailed
    assert message.to == "ops@example.com"
    assert message.subject == "[StaffPilot alert] Stripe webhook refused"
    assert message.text == "forged event"
