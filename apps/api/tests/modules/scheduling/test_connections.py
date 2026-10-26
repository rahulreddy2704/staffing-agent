"""Settings → Calendar: connecting Google (OAuth), the encrypted refresh token, disconnecting, and
an interview going through a connected calendar, with Google answered by recorded responses."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import text

from app.core.secrets import decrypt_secret
from app.modules.scheduling import calendar_sync, connections, oauth
from app.modules.scheduling.models import CalendarProviderName
from tests.modules.scheduling.helpers import (
    at,
    candidate_phone,
    create_offer,
    interviews,
    link_token,
    notices,
    page,
    pick,
    rows,
    sent_submittal,
)
from tests.modules.scheduling.test_providers import recorded
from tests.support import API, actions, invite_and_accept

REFRESH = "1//0gExampleRefreshToken"


class Google:
    """Answers Google's token, userinfo, revoke and events endpoints from recorded responses."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.token_error: dict | None = None
        self.event_status = 200
        self.refreshes = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url).split("?")[0]
        if url == "https://oauth2.googleapis.com/token":
            if self.token_error is not None:
                return httpx.Response(400, json=self.token_error)
            form = parse_qs(request.content.decode())
            if form["grant_type"] == ["refresh_token"]:
                self.refreshes += 1
                return httpx.Response(
                    200, json={"access_token": f"refreshed-{self.refreshes}", "expires_in": 3600}
                )
            return httpx.Response(200, json=recorded("google_token.json"))
        if url == "https://openidconnect.googleapis.com/v1/userinfo":
            return httpx.Response(200, json={"sub": "1", "email": "Olivia@Agency.example"})
        if url == "https://oauth2.googleapis.com/revoke":
            return httpx.Response(200, json={})
        if url.startswith("https://www.googleapis.com/calendar/v3/calendars/primary/events"):
            if self.event_status != 200:
                return httpx.Response(self.event_status, json={"error": {"message": "Forbidden"}})
            return httpx.Response(200, json=recorded("google_event_created.json"))
        raise AssertionError(f"unexpected request {request.method} {url}")

    def to(self, fragment: str, method: str = "POST") -> list[httpx.Request]:
        return [r for r in self.requests if r.method == method and fragment in str(r.url)]


@pytest.fixture
def google(monkeypatch, configure) -> Google:
    configure(
        google_calendar_client_id="google-client-id",
        google_calendar_client_secret="google-client-secret",
    )
    fake = Google()
    monkeypatch.setattr(
        connections, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(fake))
    )
    return fake


def connect(client, account, **params) -> httpx.Response:
    """The full round trip: ask for the sign-in URL, then hit the callback as Google would."""
    started = client.post(
        f"{API}/calendar/connect", json={"provider": "google"}, headers=account.headers
    )
    assert started.status_code == 200, started.text
    state = parse_qs(urlparse(started.json()["authorization_url"]).query)["state"][0]
    query = {"code": "the-code", "state": state} | params
    return client.get(
        f"{API}/calendar/callback/google",
        params=query,
        headers=account.headers,
        follow_redirects=False,
    )


def calendar(client, account) -> dict:
    response = client.get(f"{API}/calendar", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_nothing_is_connected_and_connecting_says_why_when_the_app_is_not_set_up(client, owner):
    assert calendar(client, owner) == {
        "configured": [],
        "connection": None,
        "default_timezone": "America/New_York",
    }

    response = client.post(
        f"{API}/calendar/connect", json={"provider": "google"}, headers=owner.headers
    )

    assert response.status_code == 400
    assert "isn't set up" in response.json()["detail"] and "emailed" in response.json()["detail"]


def test_connect_returns_the_providers_sign_in_url_with_a_state_for_this_user(
    client, owner, google, scheduling_clock
):
    scheduling_clock.now = datetime.now(UTC) - timedelta(hours=1)
    assert calendar(client, owner)["configured"] == ["google"]

    response = client.post(
        f"{API}/calendar/connect", json={"provider": "google"}, headers=owner.headers
    )

    url = urlparse(response.json()["authorization_url"])
    query = parse_qs(url.query)
    assert url.netloc == "accounts.google.com" and query["client_id"] == ["google-client-id"]
    assert query["redirect_uri"] == ["http://web.test/api/v1/calendar/callback/google"]
    state = oauth.read_state(query["state"][0])
    assert str(state.user_id) == owner.user_id and str(state.agency_id) == owner.agency_id
    assert state.provider is CalendarProviderName.GOOGLE


def test_the_callback_saves_an_encrypted_refresh_token_and_returns_no_secret(
    client, owner, google, admin_engine
):
    response = connect(client, owner)

    assert response.status_code == 302
    assert response.headers["location"] == "http://web.test/settings/calendar?connected=google"
    exchange = parse_qs(google.to("oauth2.googleapis.com/token")[0].content.decode())
    assert exchange["code"] == ["the-code"] and exchange["client_secret"] == [
        "google-client-secret"
    ]
    (row,) = rows(admin_engine, "SELECT * FROM calendar_connections")
    assert row["provider"] == "google" and row["account_email"] == "olivia@agency.example"
    assert row["refresh_token_encrypted"] != REFRESH.encode()
    assert REFRESH.encode() not in bytes(row["refresh_token_encrypted"])
    assert decrypt_secret(bytes(row["refresh_token_encrypted"])) == REFRESH
    assert decrypt_secret(bytes(row["access_token_encrypted"])) == "ya29.a0AfB_byExampleAccessToken"
    status = client.get(f"{API}/calendar", headers=owner.headers)
    assert status.json()["connection"]["account_email"] == "olivia@agency.example"
    assert status.json()["connection"]["status"] == "connected"
    assert REFRESH not in status.text and "ya29" not in status.text
    assert "calendar_connection.created" in actions(admin_engine, owner.agency_id)


def test_a_state_made_for_someone_else_connects_nothing(client, owner, google, admin_engine):
    other = invite_and_accept(client, owner)
    started = client.post(
        f"{API}/calendar/connect", json={"provider": "google"}, headers=other.headers
    )
    state = parse_qs(urlparse(started.json()["authorization_url"]).query)["state"][0]

    response = client.get(
        f"{API}/calendar/callback/google",
        params={"code": "c", "state": state},
        headers=owner.headers,
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert (
        "error=" in response.headers["location"] and "connected" not in response.headers["location"]
    )
    assert rows(admin_engine, "SELECT * FROM calendar_connections") == []
    assert google.to("oauth2.googleapis.com/token") == []  # the code was never exchanged


def test_denied_forged_or_incomplete_callbacks_return_to_settings_with_an_error(
    client, owner, google, admin_engine
):
    answers = [
        connect(client, owner, error="access_denied"),
        connect(client, owner, state="forged"),
        client.get(
            f"{API}/calendar/callback/google", headers=owner.headers, follow_redirects=False
        ),
    ]

    for response in answers:
        assert response.status_code == 302
        assert response.headers["location"].startswith("http://web.test/settings/calendar?error=")
    assert rows(admin_engine, "SELECT * FROM calendar_connections") == []


def test_a_refused_code_is_reported_not_raised(client, owner, google, admin_engine):
    google.token_error = {"error": "invalid_grant"}

    response = connect(client, owner)

    assert "error=" in response.headers["location"]
    assert "expired" in response.headers["location"].replace("%20", " ")
    assert rows(admin_engine, "SELECT * FROM calendar_connections") == []


def test_reconnecting_replaces_the_connection_and_disconnecting_revokes_and_deletes(
    client, owner, google, admin_engine
):
    connect(client, owner)
    connect(client, owner)
    assert len(rows(admin_engine, "SELECT * FROM calendar_connections")) == 1

    response = client.delete(f"{API}/calendar/connection", headers=owner.headers)

    assert response.status_code == 204
    assert rows(admin_engine, "SELECT * FROM calendar_connections") == []
    revoke = google.to("oauth2.googleapis.com/revoke")
    assert parse_qs(revoke[0].content.decode()) == {"token": [REFRESH]}
    assert calendar(client, owner)["connection"] is None
    assert client.delete(f"{API}/calendar/connection", headers=owner.headers).status_code == 404
    done = actions(admin_engine, owner.agency_id)
    assert "calendar_connection.updated" in done and "calendar_connection.deleted" in done


def test_a_connection_belongs_to_one_user(client, owner, google):
    other = invite_and_accept(client, owner)
    connect(client, owner)

    assert calendar(client, other)["connection"] is None
    assert client.delete(f"{API}/calendar/connection", headers=other.headers).status_code == 404


# --- an interview through the connected calendar ------------------------------------


def book_one(client, owner, sent, clock, admin_engine):
    booked = sent_submittal(client, owner)
    phone = candidate_phone(admin_engine, booked.candidate_id)
    offer = create_offer(client, owner, booked.submission_id, [at(clock, 3)])
    token = link_token(sent, phone)
    pick(client, token, "book", slot_id=page(client, token)["slots"][0]["id"])
    return booked, offer


def test_an_interview_is_created_on_the_connected_google_calendar_and_invites_the_client(
    client, owner, google, sent, mail, scheduling_clock, admin_engine
):
    connect(client, owner)

    booked, _ = book_one(client, owner, sent, scheduling_clock, admin_engine)

    (create,) = google.to("/calendars/primary/events")
    assert create.headers["Authorization"] == "Bearer ya29.a0AfB_byExampleAccessToken"
    assert dict(create.url.params) == {"sendUpdates": "all"}
    body = json.loads(create.content)
    assert body["attendees"] == [{"email": booked.client_email, "displayName": "Priya Shah"}]
    assert body["summary"].startswith("Interview: Ravi Kumar")
    (interview,) = interviews(admin_engine, owner.agency_id)
    assert interview["calendar_provider"] == "google"
    assert interview["calendar_event_id"] == "0f3a9c1d2b4e4c6f8a7b1c2d3e4f5a6b"
    assert interview["calendar_error"] is None
    # Google sends the client's invitation, so no .ics email goes out; the heads-up still does.
    assert [m for m in mail if m.attachments] == []
    seen = {
        (n["kind"], n["audience"], n["status"], n["detail"])
        for n in notices(admin_engine, owner.agency_id)
    }
    assert ("invite", "recruiter", "sent", "on your google calendar") in seen
    assert ("invite", "client", "sent", "google") in seen
    used = rows(admin_engine, "SELECT last_used_at, last_error FROM calendar_connections")[0]
    assert used["last_used_at"] is not None and used["last_error"] is None


def test_an_expired_access_token_is_refreshed_and_saved_encrypted(
    client, owner, google, sent, scheduling_clock, admin_engine
):
    connect(client, owner)
    with admin_engine.begin() as conn:
        conn.execute(
            text("UPDATE calendar_connections SET access_expires_at = now() - interval '1 hour'")
        )

    book_one(client, owner, sent, scheduling_clock, admin_engine)

    assert google.refreshes == 1
    (create,) = google.to("/calendars/primary/events")
    assert create.headers["Authorization"] == "Bearer refreshed-1"
    (row,) = rows(
        admin_engine, "SELECT access_token_encrypted, access_expires_at FROM calendar_connections"
    )
    assert decrypt_secret(bytes(row["access_token_encrypted"])) == "refreshed-1"
    assert row["access_expires_at"] is not None


def test_a_revoked_calendar_falls_back_to_the_emailed_invite_and_asks_to_reconnect(
    client, owner, google, sent, mail, scheduling_clock, admin_engine
):
    connect(client, owner)
    google.event_status = 403  # the recruiter revoked access in Google

    booked, _ = book_one(client, owner, sent, scheduling_clock, admin_engine)

    (interview,) = interviews(admin_engine, owner.agency_id)
    assert interview["calendar_provider"] == "ics_email"
    assert "emailed instead" in interview["calendar_error"]
    invites = [m for m in mail if m.attachments]
    assert sorted(m.to for m in invites) == sorted([owner.email, booked.client_email])
    status = calendar(client, owner)["connection"]
    assert status["status"] == "error" and "Connect your calendar again" in status["last_error"]
    # While it is in error, later interviews go by email without trying Google again.
    attempts = len(google.to("/calendars/primary/events"))
    calendar_sync.dispatch()
    assert len(google.to("/calendars/primary/events")) == attempts
    assert "interview.calendar_synced" in actions(admin_engine, owner.agency_id)
