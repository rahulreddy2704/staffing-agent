"""Sending email from a recruiter's own mailbox over SMTP (BS5 vendor emails, C4 outreach).

Works with Gmail and Google Workspace (an app password, which needs 2-Step Verification), Zoho
and most hosted mail. Microsoft 365 is retiring password sign-in for SMTP; it needs OAuth.

The rest of the app sends through get_smtp_transport(), so tests swap in a fake. Error messages
are safe to show the recruiter: they never include the password or the server's raw reply.
"""

import smtplib
import socket
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, formatdate
from typing import Protocol

from app.core.config import get_settings
from app.modules.integrations.errors import (
    CredentialsRejectedError,
    DeliveryUncertainError,
    RequestRejectedError,
    ServiceUnavailableError,
)
from app.modules.integrations.imap_mailbox import check_public_host

TIMEOUT_SECONDS = 20.0


@dataclass(frozen=True, slots=True)
class SmtpConfig:
    host: str
    port: int
    # "ssl" (implicit TLS, usually 465) or "starttls" (usually 587).
    security: str
    username: str
    password: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Attachment:
    filename: str
    content_type: str
    data: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    from_email: str
    from_name: str | None
    to: str
    cc: str | None
    subject: str
    text: str
    message_id: str
    attachments: tuple[Attachment, ...] = ()
    # Outreach (C4): replies go to the thread's reply+<token>@ address, and List-Unsubscribe.
    reply_to: str | None = None
    headers: tuple[tuple[str, str], ...] = ()


def build_message(email: OutgoingEmail) -> EmailMessage:
    message = EmailMessage()
    message["From"] = formataddr((email.from_name or "", email.from_email))
    message["To"] = email.to
    if email.cc:
        message["Cc"] = email.cc
    if email.reply_to:
        message["Reply-To"] = email.reply_to
    message["Subject"] = email.subject
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = email.message_id
    for name, value in email.headers:
        message[name] = value
    message.set_content(email.text)
    for attachment in email.attachments:
        # "text/calendar; method=REQUEST": the parameters go through `params`.
        media, *extras = (part.strip() for part in attachment.content_type.split(";"))
        maintype, _, subtype = media.partition("/")
        params = dict(extra.split("=", 1) for extra in extras if "=" in extra)
        message.add_attachment(
            attachment.data,
            maintype=maintype or "application",
            subtype=subtype or "octet-stream",
            filename=attachment.filename,
            params=params or None,
        )
    return message


class SmtpTransport(Protocol):
    def verify(self, config: SmtpConfig) -> None: ...

    def send(self, config: SmtpConfig, email: OutgoingEmail) -> None: ...


class SmtplibTransport:
    def _connect(self, config: SmtpConfig) -> smtplib.SMTP:
        if get_settings().environment == "production":
            check_public_host(config.host)
        context = ssl.create_default_context()
        try:
            if config.security == "ssl":
                conn: smtplib.SMTP = smtplib.SMTP_SSL(
                    config.host, config.port, timeout=TIMEOUT_SECONDS, context=context
                )
            else:
                conn = smtplib.SMTP(config.host, config.port, timeout=TIMEOUT_SECONDS)
                conn.starttls(context=context)
        except socket.gaierror:
            raise RequestRejectedError(f"Couldn't find the mail server {config.host!r}.") from None
        except smtplib.SMTPNotSupportedError:
            raise RequestRejectedError(
                "The mail server doesn't offer STARTTLS on that port. Try SSL on port 465."
            ) from None
        except (TimeoutError, ConnectionError, ssl.SSLError, smtplib.SMTPException, OSError) as exc:
            raise ServiceUnavailableError(
                f"Couldn't reach the mail server {config.host}:{config.port} "
                f"({type(exc).__name__})."
            ) from None
        try:
            conn.login(config.username, config.password)
        except smtplib.SMTPAuthenticationError:
            conn.close()
            raise CredentialsRejectedError(
                "The mail server rejected the username or password. For Gmail, use an app password."
            ) from None
        except (smtplib.SMTPException, OSError) as exc:
            conn.close()
            raise ServiceUnavailableError(
                f"The mail server closed the connection ({type(exc).__name__})."
            ) from None
        return conn

    def verify(self, config: SmtpConfig) -> None:
        conn = self._connect(config)
        try:
            conn.quit()
        except (smtplib.SMTPException, OSError):
            conn.close()

    def send(self, config: SmtpConfig, email: OutgoingEmail) -> None:
        conn = self._connect(config)
        try:
            conn.send_message(build_message(email))
        except smtplib.SMTPRecipientsRefused:
            raise RequestRejectedError(f"The mail server refused the address {email.to}.") from None
        except smtplib.SMTPSenderRefused:
            raise RequestRejectedError(
                f"The mail server won't send as {email.from_email}. Use the mailbox's own address."
            ) from None
        except (smtplib.SMTPDataError, smtplib.SMTPResponseException) as exc:
            if 400 <= exc.smtp_code < 500:
                raise ServiceUnavailableError("The mail server asked to try again later.") from None
            raise RequestRejectedError(
                f"The mail server refused the email ({exc.smtp_code})."
            ) from None
        except (smtplib.SMTPException, OSError) as exc:
            raise DeliveryUncertainError(
                f"The connection dropped while sending ({type(exc).__name__})."
            ) from None
        finally:
            try:
                conn.quit()
            except (smtplib.SMTPException, OSError):
                conn.close()


def get_smtp_transport() -> SmtpTransport:
    return SmtplibTransport()
