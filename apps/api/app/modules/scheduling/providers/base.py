"""The calendar adapter interface (rule 16: vendors sit behind an adapter).

A provider creates, updates and cancels one interview's event on a recruiter's calendar and
invites the attendees it is given. The candidate is never an attendee: candidate messages go
through outreach, where consent, opt-outs and quiet hours apply. Besides Google Calendar and
Microsoft Graph (written against their documented REST APIs, used once a recruiter connects an
account), the built-in IcsEmailProvider needs no account: it emails a .ics invite.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Attendee:
    email: str
    name: str | None = None


@dataclass(frozen=True, slots=True)
class EventSpec:
    """Everything a calendar needs. Times are timezone-aware; `timezone` is the IANA zone the
    interview is held in (for providers that store a zone with the event)."""

    uid: str
    sequence: int
    title: str
    description: str
    starts_at: datetime
    ends_at: datetime
    timezone: str
    organizer: Attendee
    # Invited besides the organizer: the client contact.
    attendees: tuple[Attendee, ...] = ()
    location: str | None = None
    meeting_link: str | None = None


@dataclass(frozen=True, slots=True)
class ProviderEvent:
    external_id: str
    # The attendee emails the provider itself told (Google and Outlook send their own
    # invitations; the .ics provider emails them). The organizer is included when they were
    # emailed, so a calendar provider leaves them out: the event is on their calendar.
    notified: tuple[str, ...] = ()
    # (email, reason) for invitations the provider tried and couldn't send.
    failed: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class BusyRange:
    start: datetime
    end: datetime


class CalendarError(Exception):
    """The provider couldn't do it. `message` is safe to show the recruiter."""

    def __init__(self, message: str, *, reauthorize: bool = False, retryable: bool = False) -> None:
        super().__init__(message)
        self.message = message
        # A reconnect fixes it (the token was revoked or expired for good).
        self.reauthorize = reauthorize
        # Trying again later may work (provider down, rate limited).
        self.retryable = retryable


class FreeBusyUnsupported(Exception):
    """The provider can't tell when the recruiter is busy (the .ics provider)."""


class CalendarProvider(Protocol):
    name: str

    def create_event(self, spec: EventSpec) -> ProviderEvent: ...

    def update_event(self, external_id: str, spec: EventSpec) -> ProviderEvent: ...

    def cancel_event(self, external_id: str, spec: EventSpec) -> ProviderEvent: ...

    def free_busy(self, start: datetime, end: datetime) -> list[BusyRange]:
        """Busy periods on the recruiter's calendar. Optional: raises FreeBusyUnsupported."""
        ...
