"""The built-in calendar provider: needs no account. It emails an iCalendar invite (METHOD:REQUEST,
or METHOD:CANCEL with a higher SEQUENCE) to the organizer and each attendee, so the interview
lands on their calendars through any mail client.

Mail goes from the recruiter's own mailbox when they connected one (BS5), which also makes the
organizer address match the sender, otherwise from the platform's email sender.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from email.utils import formataddr, make_msgid

from app.core.config import get_settings
from app.modules.integrations import smtp_sender
from app.modules.integrations.email_sender import (
    EmailAttachment,
    EmailDeliveryError,
    EmailMessage,
    EmailRejectedError,
    get_email_sender,
)
from app.modules.integrations.errors import IntegrationError
from app.modules.scheduling import clock, formatting, ics
from app.modules.scheduling.providers.base import (
    Attendee,
    BusyRange,
    CalendarError,
    EventSpec,
    FreeBusyUnsupported,
    ProviderEvent,
)

logger = logging.getLogger(__name__)
CONTENT_TYPE = "text/calendar; method={method}; charset=UTF-8"


@dataclass(frozen=True, slots=True)
class Mailer:
    """How an invite is sent. `smtp` is the recruiter's connected mailbox, or None for the
    platform sender."""

    smtp: smtp_sender.SmtpConfig | None = None
    from_email: str | None = None
    from_name: str | None = None

    def send_plain(self, *, to: str, subject: str, text: str) -> None:
        """A plain email (a reminder or a heads-up to the recruiter), no calendar file."""
        self.send(to=to, subject=subject, text=text, ics_data=None, method="")

    def send(
        self, *, to: str, subject: str, text: str, ics_data: bytes | None, method: str
    ) -> None:
        content_type = CONTENT_TYPE.format(method=method)
        attachments = (
            (smtp_sender.Attachment("invite.ics", content_type, ics_data),) if ics_data else ()
        )
        if self.smtp is not None and self.from_email:
            smtp_sender.get_smtp_transport().send(
                self.smtp,
                smtp_sender.OutgoingEmail(
                    from_email=self.from_email,
                    from_name=self.from_name,
                    to=to,
                    cc=None,
                    subject=subject,
                    text=text,
                    message_id=make_msgid(domain=self.from_email.rpartition("@")[2] or None),
                    attachments=attachments,
                ),
            )
            return
        settings = get_settings()
        sender = formataddr((self.from_name or "", settings.outreach_email_from))
        get_email_sender().send(
            EmailMessage(
                to=to,
                subject=subject,
                text=text,
                from_address=sender,
                reply_to=self.from_email,
                attachments=(
                    (EmailAttachment("invite.ics", content_type, ics_data),) if ics_data else ()
                ),
            )
        )


def _subject(spec: EventSpec, method: str) -> str:
    prefix = {"CANCEL": "Cancelled: ", "REQUEST": "Updated: " if spec.sequence else ""}[method]
    return f"{prefix}{spec.title} ({formatting.when(spec.starts_at, spec.timezone)})"[:200]


def _body(spec: EventSpec, method: str) -> str:
    lines = [
        "This interview has been cancelled." if method == "CANCEL" else spec.title,
        "",
        f"When: {formatting.when_range(spec.starts_at, spec.ends_at, spec.timezone)}",
    ]
    if spec.location:
        lines.append(f"Where: {spec.location}")
    if spec.meeting_link:
        lines.append(f"Join: {spec.meeting_link}")
    if spec.description and method != "CANCEL":
        lines += ["", spec.description]
    lines += ["", "The calendar invite is attached; open it to add or remove the event."]
    return "\n".join(lines)


class IcsEmailProvider:
    name = "ics_email"

    def __init__(self, mailer: Mailer) -> None:
        self._mailer = mailer

    def _send_all(self, spec: EventSpec, method: str) -> ProviderEvent:
        invite = ics.build(spec, method, now=clock.now()).encode()
        notified, failed = [], []
        people: list[Attendee] = [spec.organizer, *spec.attendees]
        for person in people:
            try:
                self._mailer.send(
                    to=person.email,
                    subject=_subject(spec, method),
                    text=_body(spec, method),
                    ics_data=invite,
                    method=method,
                )
                notified.append(person.email)
            except (IntegrationError, EmailDeliveryError, EmailRejectedError) as exc:
                reason = getattr(exc, "message", None) or str(exc)
                logger.warning("calendar invite to %s failed: %s", person.email, reason)
                failed.append((person.email, reason[:300]))
        if not notified:
            raise CalendarError(
                "The invite emails couldn't be sent: "
                + (failed[0][1] if failed else "no recipient"),
                retryable=True,
            )
        return ProviderEvent(spec.uid, tuple(notified), tuple(failed))

    def create_event(self, spec: EventSpec) -> ProviderEvent:
        return self._send_all(spec, "REQUEST")

    def update_event(self, external_id: str, spec: EventSpec) -> ProviderEvent:
        return self._send_all(spec, "REQUEST")

    def cancel_event(self, external_id: str, spec: EventSpec) -> ProviderEvent:
        return self._send_all(spec, "CANCEL")

    def free_busy(self, start: datetime, end: datetime) -> list[BusyRange]:
        raise FreeBusyUnsupported
