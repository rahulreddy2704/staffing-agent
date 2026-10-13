"""Google Calendar, over the documented REST API (Calendar API v3, events and freeBusy).

- Events are created with a client-chosen id (the interview's id in hex, a valid base32hex id), so
  a retry after a lost answer finds the event (409) instead of creating a second one.
- `sendUpdates=all` makes Google email its own invitation, update and cancellation to the
  attendees (the client contact). The organizer's calendar just gets the event.
"""

from datetime import UTC, datetime
from urllib.parse import quote

import httpx

from app.modules.scheduling.oauth import TokenSource
from app.modules.scheduling.providers.base import (
    BusyRange,
    EventSpec,
    ProviderEvent,
)
from app.modules.scheduling.providers.rest import RestCalendar

API = "https://www.googleapis.com/calendar/v3"


def event_id(uid: str) -> str:
    """Google ids are 5 to 1024 characters of a-v and 0-9; the uid's hex digits qualify."""
    digits = "".join(
        ch for ch in uid.split("@")[0].lower() if ch in "0123456789abcdefghijklmnopqrstuv"
    )
    return digits[:64].ljust(5, "0")


def _body(spec: EventSpec) -> dict[str, object]:
    description = spec.description
    if spec.meeting_link and spec.meeting_link not in description:
        description = f"{description}\n\nJoin: {spec.meeting_link}".strip()
    body: dict[str, object] = {
        "summary": spec.title,
        "description": description,
        "start": {
            "dateTime": spec.starts_at.astimezone(UTC).isoformat(),
            "timeZone": spec.timezone,
        },
        "end": {"dateTime": spec.ends_at.astimezone(UTC).isoformat(), "timeZone": spec.timezone},
        "attendees": [
            {"email": who.email, **({"displayName": who.name} if who.name else {})}
            for who in spec.attendees
        ],
        "reminders": {"useDefault": True},
        "status": "confirmed",
    }
    place = spec.location or spec.meeting_link
    if place:
        body["location"] = place
    return body


class GoogleCalendarProvider:
    name = "google"

    def __init__(
        self, http: httpx.Client, tokens: TokenSource, calendar_id: str = "primary"
    ) -> None:
        self._rest = RestCalendar(http, tokens)
        self._calendar = quote(calendar_id, safe="")
        self._calendar_id = calendar_id

    def _events(self, external_id: str | None = None) -> str:
        base = f"{API}/calendars/{self._calendar}/events"
        return f"{base}/{quote(external_id, safe='')}" if external_id else base

    def _result(self, spec: EventSpec, external_id: str) -> ProviderEvent:
        return ProviderEvent(external_id, tuple(who.email for who in spec.attendees))

    def create_event(self, spec: EventSpec) -> ProviderEvent:
        body = {"id": event_id(spec.uid), **_body(spec)}
        response = self._rest.request(
            "POST",
            self._events(),
            ok=(200, 201),
            quiet=(409,),
            json=body,
            params={"sendUpdates": "all"},
        )
        if response.status_code == 409:
            # Created by an earlier try whose answer was lost: bring it up to date instead.
            return self.update_event(body["id"], spec)
        return self._result(spec, str(response.json().get("id") or body["id"]))

    def update_event(self, external_id: str, spec: EventSpec) -> ProviderEvent:
        self._rest.request(
            "PATCH",
            self._events(external_id),
            json=_body(spec),
            params={"sendUpdates": "all"},
        )
        return self._result(spec, external_id)

    def cancel_event(self, external_id: str, spec: EventSpec) -> ProviderEvent:
        # 404 and 410: the recruiter already deleted it.
        self._rest.request(
            "DELETE",
            self._events(external_id),
            ok=(200, 204),
            quiet=(404, 410),
            params={"sendUpdates": "all"},
        )
        return self._result(spec, external_id)

    def free_busy(self, start: datetime, end: datetime) -> list[BusyRange]:
        response = self._rest.request(
            "POST",
            f"{API}/freeBusy",
            json={
                "timeMin": start.astimezone(UTC).isoformat(),
                "timeMax": end.astimezone(UTC).isoformat(),
                "items": [{"id": self._calendar_id}],
            },
        )
        calendars = response.json().get("calendars", {})
        busy = (calendars.get(self._calendar_id) or {}).get("busy", [])
        return [
            BusyRange(
                datetime.fromisoformat(item["start"].replace("Z", "+00:00")),
                datetime.fromisoformat(item["end"].replace("Z", "+00:00")),
            )
            for item in busy
        ]
