"""A recruiter's own outgoing mailbox (BS5): saved, tested, used to send vendor emails.

Saving signs in to the mail server first, so a wrong password is caught in the form rather
than when the first vendor email fails. The password is encrypted at rest and only decrypted
here, right before a connection.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError, NotFoundError
from app.core.secrets import SecretUnreadableError, decrypt_secret, encrypt_secret
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.integrations import smtp_sender
from app.modules.integrations.errors import IntegrationError
from app.modules.mailboxes.models import UserMailbox
from app.modules.mailboxes.schemas import MailboxIn


def _now() -> datetime:
    return datetime.now(UTC)


def get_mailbox(db: Session, user_id: uuid.UUID) -> UserMailbox | None:
    return db.scalar(select(UserMailbox).where(UserMailbox.user_id == user_id))


def smtp_config(mailbox: UserMailbox) -> smtp_sender.SmtpConfig:
    """Connection settings with the decrypted password. Raises DomainError if unreadable."""
    try:
        password = decrypt_secret(mailbox.secret_encrypted)
    except SecretUnreadableError as exc:
        raise DomainError(str(exc)) from None
    return smtp_sender.SmtpConfig(
        host=mailbox.smtp_host,
        port=mailbox.smtp_port,
        security=mailbox.security.value,
        username=mailbox.username,
        password=password,
    )


def _log(tenant: TenantContext, mailbox: UserMailbox, action: str, **metadata: object) -> None:
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action=action,
        entity_type="user_mailbox",
        entity_id=mailbox.id,
        metadata={"host": mailbox.smtp_host, "from_email": mailbox.from_email, **metadata},
    )


def save_mailbox(tenant: TenantContext, data: MailboxIn) -> UserMailbox:
    """Connect or change the signed-in user's mailbox, after a successful sign-in with it."""
    db = tenant.db
    mailbox = db.scalar(
        select(UserMailbox).where(UserMailbox.user_id == tenant.user_id).with_for_update()
    )
    same_account = mailbox is not None and (mailbox.smtp_host, mailbox.username) == (
        data.smtp_host.lower(),
        data.username,
    )
    if data.password is None and not same_account:
        raise DomainError("Enter the mailbox password (for Gmail, an app password).")
    password = data.password
    if password is None:
        assert mailbox is not None
        password = smtp_config(mailbox).password
    config = smtp_sender.SmtpConfig(
        host=data.smtp_host.lower(),
        port=data.smtp_port,
        security=data.security.value,
        username=data.username,
        password=password,
    )
    try:
        smtp_sender.get_smtp_transport().verify(config)
    except IntegrationError as exc:
        raise DomainError(exc.message) from None

    created = mailbox is None
    if mailbox is None:
        mailbox = UserMailbox(user_id=tenant.user_id)
        db.add(mailbox)
    mailbox.from_name = data.from_name
    mailbox.from_email = str(data.from_email)
    mailbox.smtp_host = config.host
    mailbox.smtp_port = config.port
    mailbox.security = data.security
    mailbox.username = config.username
    mailbox.secret_encrypted = encrypt_secret(password)
    mailbox.verified_at = _now()
    mailbox.last_error = None
    db.flush()
    _log(tenant, mailbox, "user_mailbox.connected" if created else "user_mailbox.updated")
    db.commit()
    return mailbox


def verify_mailbox(tenant: TenantContext) -> UserMailbox:
    """Sign in again with the saved settings, and record the result."""
    db = tenant.db
    mailbox = db.scalar(
        select(UserMailbox).where(UserMailbox.user_id == tenant.user_id).with_for_update()
    )
    if mailbox is None:
        raise NotFoundError("Connect your mailbox first.")
    try:
        smtp_sender.get_smtp_transport().verify(smtp_config(mailbox))
    except (IntegrationError, DomainError) as exc:
        mailbox.last_error = exc.message[:1000]
        _log(tenant, mailbox, "user_mailbox.test_failed", error=mailbox.last_error)
    else:
        mailbox.verified_at, mailbox.last_error = _now(), None
        _log(tenant, mailbox, "user_mailbox.tested")
    db.commit()
    return mailbox


def delete_mailbox(tenant: TenantContext) -> None:
    db = tenant.db
    mailbox = get_mailbox(db, tenant.user_id)
    if mailbox is None:
        return
    _log(tenant, mailbox, "user_mailbox.disconnected")
    db.delete(mailbox)
    db.commit()
