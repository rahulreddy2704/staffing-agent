"""Outlook and Microsoft 365 calendars, over the documented Microsoft Graph REST API (v1.0).

- `transactionId` (the interview's uid) makes event creation idempotent, so a retry after a lost
  answer doesn't create a second event.
- Graph emails its own invitation, update and cancellation to the attendees (the client
  contact); the organizer's calendar just gets the event.
- Cancelling an event with attendees uses the `cancel` action (which notifies them); an event
  without any can only be deleted.
"""

from datetime import UTC, datetime
from urllib.parse import quote

import httpx

from app.modules.scheduling.oauth import TokenSource
from app.modules.scheduling.providers.base import (
    BusyRange,
    CalendarError,
    EventSpec,
    ProviderEvent,
)
from app.modules.scheduling.providers.rest import RestCalendar

API = "https://graph.microsoft.com/v1.0"
UTC_HEADER = {"Prefer": 'outlook.timezone="UTC"'}


def _utc(moment: datetime) -> dict[str, str]:
    return {
        "dateTime": moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
        "timeZone": "UTC",
    }


def _body(spec: EventSpec) -> dict[str, object]:
    description = spec.description
    if spec.meeting_link and spec.meeting_link not in description:
        description = f"{description}\n\nJoin: {spec.meeting_link}".strip()
    body: dict[str, object] = {
        "subject": spec.title,
        "body": {"contentType": "text", "content": description},
        "start": _utc(spec.starts_at),
        "end": _utc(spec.ends_at),
        "attendees": [
            {
                "emailAddress": {"address": who.email, **({"name": who.name} if who.name else {})},
                "type": "required",
            }
            for who in spec.attendees
        ],
    }
    place = spec.location or spec.meeting_link
    if place:
        body["location"] = {"displayName": place}
    return body


class MicrosoftGraphProvider:
    name = "microsoft"

    def __init__(
        self,
        http: httpx.Client,
        tokens: TokenSource,
        calendar_id: str = "primary",
        account_email: str | None = None,
    ) -> None:
        self._rest = RestCalendar(http, tokens)
        self._account = account_email
        self._events_url = (
            f"{API}/me/events"
            if calendar_id == "primary"
            else f"{API}/me/calendars/{quote(calendar_id, safe='')}/events"
        )

    def _result(self, spec: EventSpec, external_id: str) -> ProviderEvent:
        return ProviderEvent(external_id, tuple(who.email for who in spec.attendees))

    def create_event(self, spec: EventSpec) -> ProviderEvent:
        response = self._rest.request(
            "POST",
            self._events_url,
            ok=(200, 201),
            json={**_body(spec), "transactionId": spec.uid.split("@")[0]},
            headers=UTC_HEADER,
        )
        external_id = response.json().get("id")
        if not external_id:
            raise CalendarError("The calendar didn't return the event it created.")
        return self._result(spec, str(external_id))

    def update_event(self, external_id: str, spec: EventSpec) -> ProviderEvent:
        self._rest.request(
            "PATCH",
            f"{API}/me/events/{quote(external_id, safe='')}",
            json=_body(spec),
            headers=UTC_HEADER,
        )
        return self._result(spec, external_id)

    def cancel_event(self, external_id: str, spec: EventSpec) -> ProviderEvent:
        url = f"{API}/me/events/{quote(external_id, safe='')}"
        if spec.attendees:
            try:
                self._rest.request(
                    "POST",
                    f"{url}/cancel",
                    ok=(200, 202, 204),
                    quiet=(404,),
                    json={"Comment": "This interview was cancelled."},
                )
                return self._result(spec, external_id)
            except CalendarError as exc:
                if exc.reauthorize or exc.retryable:
                    raise
                # Not the organizer, or no longer a meeting: remove it from the calendar.
        self._rest.request("DELETE", url, ok=(200, 204), quiet=(404,))
        return self._result(spec, external_id)

    def free_busy(self, start: datetime, end: datetime) -> list[BusyRange]:
        if not self._account:
            raise CalendarError("The calendar's email address isn't known; reconnect it.")
        response = self._rest.request(
            "POST",
            f"{API}/me/calendar/getSchedule",
            json={
                "schedules": [self._account],
                "startTime": _utc(start),
                "endTime": _utc(end),
                "availabilityViewInterval": 30,
            },
        )
        rows = response.json().get("value") or [{}]
        busy = []
        for item in rows[0].get("scheduleItems", []):
            if item.get("status") == "free":
                continue
            busy.append(BusyRange(_graph_time(item["start"]), _graph_time(item["end"])))
        return busy


def _graph_time(value: dict[str, str]) -> datetime:
    """Graph gives "2026-10-14T19:00:00.0000000" plus a zone name; getSchedule answers in the
    zone asked for, UTC here."""
    text = value["dateTime"].split(".")[0]
    return datetime.fromisoformat(text).replace(tzinfo=UTC)
