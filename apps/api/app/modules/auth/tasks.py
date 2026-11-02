import logging
import uuid

from app.core.config import get_settings
from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.emails import build_invite_email, invite_token, invite_url
from app.modules.auth.models import Agency, Invite, InviteStatus, User
from app.modules.integrations.email_sender import (
    EmailDeliveryError,
    EmailMessage,
    get_email_sender,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="auth.send_invite_email",
    autoretry_for=(EmailDeliveryError,),
    retry_backoff=True,
    max_retries=5,
)
def send_invite_email(agency_id: str, invite_id: str, nonce: str) -> None:
    """Email the invite link. Receives only ids and the (non-secret) nonce, never the token."""
    with tenant_session(uuid.UUID(agency_id)) as db:
        invite = db.get(Invite, uuid.UUID(invite_id))
        if invite is None or invite.status is not InviteStatus.PENDING:
            logger.info("invite %s is no longer pending; not emailing", invite_id)
            return
        if invite.token_nonce != nonce:
            logger.info("invite %s was resent with a newer link; skipping the old one", invite_id)
            return
        agency = db.get(Agency, invite.agency_id)
        inviter = db.get(User, invite.invited_by_user_id) if invite.invited_by_user_id else None
        assert agency is not None  # the tenant session is bound to this agency
        url = invite_url(invite_token(invite.id, nonce))
        get_email_sender().send(build_invite_email(invite, agency, inviter, url))
        log_activity(
            db,
            actor=Actor.system(),
            action="invite.sent",
            entity_type="invite",
            entity_id=invite.id,
            metadata={"email": invite.email},
        )
        db.commit()


@celery_app.task(name="auth.send_security_alert", ignore_result=True)
def send_security_alert(subject: str, body: str) -> None:
    """Email an operations alert (core/alerts.py) to SECURITY_ALERT_EMAIL."""
    address = get_settings().security_alert_email
    if not address:
        return
    get_email_sender().send(
        EmailMessage(to=address, subject=f"[StaffPilot alert] {subject}", text=body)
    )
