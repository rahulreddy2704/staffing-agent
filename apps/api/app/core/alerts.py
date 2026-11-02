"""Operations alerts by email: sign-in bursts against one account, forged webhooks, usage at 80%.

The mail goes to SECURITY_ALERT_EMAIL. It's sent by a Celery task, so a request never waits on the
mail provider. The same alert is sent at most once a minute per key, so an attacker can't turn
the alert channel into a flood. Every alert is also logged at ERROR level.
"""

import logging

from app.core.config import get_settings
from app.core.limits import auth_limiter

logger = logging.getLogger(__name__)


def security_alert(key: str, subject: str, body: str) -> None:
    logger.error("security alert: %s", subject)
    if not get_settings().security_alert_email:
        return
    if not auth_limiter.allow(("alert", key), 1):
        return
    from app.modules.auth.tasks import send_security_alert  # the task module imports Celery

    send_security_alert.delay(subject, body)
