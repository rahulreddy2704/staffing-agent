"""Google Calendar and Microsoft Graph, and their OAuth flow, against recorded responses on a mock
HTTP transport (tests/fixtures/calendar). Nothing here reaches Google or Microsoft; what is
checked is the request each call builds and how each answer is read."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.modules.scheduling import oauth
from app.modules.scheduling.models import CalendarProviderName
from app.modules.scheduling.providers.base import Attendee, CalendarError, EventSpec
from app.modules.scheduling.providers.google import GoogleCalendarProvider, event_id
from app.modules.scheduling.providers.microsoft import MicrosoftGraphProvider

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "calendar"
GOOGLE, MICROSOFT = CalendarProviderName.GOOGLE, CalendarProviderName.MICROSOFT
UID = "0f3a9c1d2b4e4c6f8a7b1c2d3e4f5a6b@app.example.com"


def recorded(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


class Mock:
    """A transport that answers from a queue and keeps every request."""

    def __init__(self, *answers: httpx.Response | Callable[[httpx.Request], httpx.Response]):
        self.requests: list[httpx.Request] = []
        self._answers = list(answers)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self._answers.pop(0)
        return answer(request) if callable(answer) else answer

    @property
    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self))

    def body(self, index: int = -1) -> dict:
        return json.loads(self.requests[index].content)


def ok(payload: dict, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=payload)


@pytest.fixture
def apps(configure):
    configure(
        google_calendar_client_id="google-client-id",
        google_calendar_client_secret="google-client-secret",
        microsoft_calendar_client_id="ms-client-id",
        microsoft_calendar_client_secret="ms-client-secret",
        microsoft_calendar_tenant="contoso-tenant",
        public_api_url="https://app.example.com",
    )


def tokens(
    name: CalendarProviderName, mock: Mock, *, access="at-1", fresh=True
) -> oauth.TokenSource:
    config = oauth.provider_config(name)
    assert config is not None
    expires = datetime.now(UTC) + timedelta(hours=1 if fresh else -1)
    return oauth.TokenSource(
        config, mock.client, refresh_token="rt-1", access_token=access, expires_at=expires
    )


def spec(**overrides) -> EventSpec:
    values = {
        "uid": UID,
        "sequence": 0,
        "title": "Interview: Ravi Kumar - Senior Java Developer",
        "description": "Video interview with Ravi Kumar.",
        "starts_at": datetime(2026, 10, 14, 19, 0, tzinfo=UTC),
        "ends_at": datetime(2026, 10, 14, 19, 30, tzinfo=UTC),
        "timezone": "America/Chicago",
        "organizer": Attendee("olivia@agency.example", "Olivia Owner"),
        "attendees": (Attendee("priya@contoso.example", "Priya Shah"),),
        "meeting_link": "https://meet.example.com/abc",
    }
    return EventSpec(**(values | overrides))


# --- configuration and the authorization URL --------------------------------------------------


def test_a_provider_is_off_until_its_client_id_and_secret_are_set(configure):
    assert oauth.configured_providers() == []
    configure(google_calendar_client_id="id")
    assert oauth.provider_config(GOOGLE) is None  # the secret is missing too
    configure(google_calendar_client_secret="secret")
    assert oauth.configured_providers() == [GOOGLE]


def test_the_google_authorization_url_asks_for_offline_calendar_access(apps):
    config = oauth.provider_config(GOOGLE)
    url = urlparse(oauth.authorization_url(config, "the-state"))
    query = {key: values[0] for key, values in parse_qs(url.query).items()}

    assert (
        f"{url.scheme}://{url.netloc}{url.path}" == "https://accounts.google.com/o/oauth2/v2/auth"
    )
    assert query["client_id"] == "google-client-id"
    assert query["redirect_uri"] == "https://app.example.com/api/v1/calendar/callback/google"
    assert query["response_type"] == "code" and query["state"] == "the-state"
    assert query["access_type"] == "offline" and query["prompt"] == "consent"
    assert "https://www.googleapis.com/auth/calendar.events" in query["scope"].split()
    assert "client_secret" not in query


def test_the_microsoft_authorization_url_uses_the_configured_tenant(apps):
    url = urlparse(oauth.authorization_url(oauth.provider_config(MICROSOFT), "s"))
    query = {key: values[0] for key, values in parse_qs(url.query).items()}

    assert url.path == "/contoso-tenant/oauth2/v2.0/authorize"
    assert query["scope"].split() == ["offline_access", "User.Read", "Calendars.ReadWrite"]
    assert query["redirect_uri"].endswith("/api/v1/calendar/callback/microsoft")


def test_state_names_the_user_and_expires_and_cannot_be_forged(apps):
    import uuid

    user, agency = uuid.uuid4(), uuid.uuid4()
    state = oauth.make_state(user, agency, GOOGLE)

    parsed = oauth.read_state(state)
    assert parsed == oauth.State(user, agency, GOOGLE)
    assert oauth.read_state(state + "x") is None
    assert oauth.read_state("not a token") is None
    old = oauth.make_state(user, agency, GOOGLE, now=datetime.now(UTC) - timedelta(hours=1))
    assert oauth.read_state(old) is None
    # A login token signed with the same key isn't a calendar state.
    from app.core.security import create_access_token

    assert oauth.read_state(create_access_token(user, agency)[0]) is None


# --- tokens ------------------------------------


def test_the_code_is_exchanged_with_the_client_secret_and_redirect_uri(apps):
    mock = Mock(ok(recorded("google_token.json")))

    result = oauth.exchange_code(oauth.provider_config(GOOGLE), "the-code", mock.client)

    request = mock.requests[0]
    assert request.method == "POST" and str(request.url) == "https://oauth2.googleapis.com/token"
    form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
    assert form == {
        "grant_type": "authorization_code",
        "code": "the-code",
        "redirect_uri": "https://app.example.com/api/v1/calendar/callback/google",
        "client_id": "google-client-id",
        "client_secret": "google-client-secret",
    }
    assert result.access_token == "ya29.a0AfB_byExampleAccessToken"
    assert result.refresh_token == "1//0gExampleRefreshToken"
    assert result.expires_at > datetime.now(UTC) + timedelta(minutes=50)


def test_a_refresh_keeps_the_old_token_when_the_provider_sends_none_and_takes_a_rotated_one(apps):
    kept = Mock(ok({"access_token": "new-at", "expires_in": 3600}))
    rotated = Mock(ok(recorded("microsoft_token.json")))

    first = oauth.refresh(oauth.provider_config(GOOGLE), "old-rt", kept.client)
    second = oauth.refresh(oauth.provider_config(MICROSOFT), "old-rt", rotated.client)

    assert first.refresh_token == "old-rt" and first.access_token == "new-at"
    assert second.refresh_token == "M.C507_BAY.0.U.-ExampleRefreshToken"
    form = parse_qs(kept.requests[0].content.decode())
    assert form["grant_type"] == ["refresh_token"] and form["refresh_token"] == ["old-rt"]
    assert (
        str(rotated.requests[0].url)
        == "https://login.microsoftonline.com/contoso-tenant/oauth2/v2.0/token"
    )


@pytest.mark.parametrize(
    ("status", "body", "reauthorize", "retryable"),
    [
        (400, {"error": "invalid_grant"}, True, False),
        (400, {"error": "invalid_client"}, False, False),
        (503, {}, False, True),
        (429, {}, False, True),
    ],
)
def test_token_errors_say_whether_to_reconnect_or_try_again(
    apps, status, body, reauthorize, retryable
):
    mock = Mock(ok(body, status))

    with pytest.raises(CalendarError) as caught:
        oauth.refresh(oauth.provider_config(GOOGLE), "rt-secret-value", mock.client)

    assert caught.value.reauthorize is reauthorize and caught.value.retryable is retryable
    assert "rt-secret-value" not in caught.value.message  # never echoes a credential


def test_the_account_email_comes_from_userinfo_or_graph_me(apps):
    google = Mock(ok({"sub": "1", "email": "Olivia@Agency.example"}))
    graph = Mock(
        ok({"displayName": "Olivia", "mail": None, "userPrincipalName": "olivia@agency.example"})
    )

    assert (
        oauth.account_email(oauth.provider_config(GOOGLE), "at", google.client)
        == "olivia@agency.example"
    )
    assert (
        oauth.account_email(oauth.provider_config(MICROSOFT), "at", graph.client)
        == "olivia@agency.example"
    )
    assert google.requests[0].headers["Authorization"] == "Bearer at"
    assert (
        oauth.account_email(oauth.provider_config(GOOGLE), "at", Mock(ok({}, 401)).client) is None
    )


def test_google_revokes_the_grant_and_microsoft_has_no_such_call(apps):
    google, graph = Mock(ok({})), Mock()

    oauth.revoke(oauth.provider_config(GOOGLE), "rt", google.client)
    oauth.revoke(oauth.provider_config(MICROSOFT), "rt", graph.client)

    assert str(google.requests[0].url) == "https://oauth2.googleapis.com/revoke"
    assert parse_qs(google.requests[0].content.decode()) == {"token": ["rt"]}
    assert graph.requests == []


def test_an_expired_access_token_is_refreshed_before_the_call(apps):
    mock = Mock(
        ok({"access_token": "fresh-at", "expires_in": 3600}),
        ok(recorded("google_event_created.json"), 200),
    )
    provider = GoogleCalendarProvider(mock.client, tokens(GOOGLE, mock, fresh=False))

    provider.create_event(spec())

    assert str(mock.requests[0].url) == "https://oauth2.googleapis.com/token"
    assert mock.requests[1].headers["Authorization"] == "Bearer fresh-at"


# --- Google Calendar -------------------------------------------------------------------------


def test_google_create_builds_the_documented_request_and_reads_the_event(apps):
    mock = Mock(ok(recorded("google_event_created.json")))
    provider = GoogleCalendarProvider(mock.client, tokens(GOOGLE, mock))

    result = provider.create_event(spec())

    request = mock.requests[0]
    assert request.method == "POST"
    assert request.url.path == "/calendar/v3/calendars/primary/events"
    assert dict(request.url.params) == {"sendUpdates": "all"}
    assert request.headers["Authorization"] == "Bearer at-1"
    body = mock.body()
    assert body["id"] == "0f3a9c1d2b4e4c6f8a7b1c2d3e4f5a6b" == event_id(UID)
    assert body["summary"] == "Interview: Ravi Kumar - Senior Java Developer"
    assert body["start"] == {"dateTime": "2026-10-14T19:00:00+00:00", "timeZone": "America/Chicago"}
    assert body["end"]["dateTime"] == "2026-10-14T19:30:00+00:00"
    assert body["attendees"] == [{"email": "priya@contoso.example", "displayName": "Priya Shah"}]
    assert "Join: https://meet.example.com/abc" in body["description"]
    assert body["location"] == "https://meet.example.com/abc"
    assert result.external_id == "0f3a9c1d2b4e4c6f8a7b1c2d3e4f5a6b"
    assert result.notified == ("priya@contoso.example",)


def test_google_create_after_a_lost_answer_updates_instead_of_duplicating(apps):
    mock = Mock(
        ok({"error": {"code": 409, "message": "The requested identifier already exists."}}, 409),
        ok({}),
    )
    provider = GoogleCalendarProvider(mock.client, tokens(GOOGLE, mock))

    result = provider.create_event(spec())

    assert [r.method for r in mock.requests] == ["POST", "PATCH"]
    assert mock.requests[1].url.path.endswith("/events/0f3a9c1d2b4e4c6f8a7b1c2d3e4f5a6b")
    assert result.external_id == "0f3a9c1d2b4e4c6f8a7b1c2d3e4f5a6b"


def test_google_update_and_cancel(apps):
    mock = Mock(
        ok({}),
        httpx.Response(204),
        httpx.Response(410, json={"error": {"message": "Resource has been deleted"}}),
    )
    provider = GoogleCalendarProvider(mock.client, tokens(GOOGLE, mock))

    provider.update_event("evt1", spec(sequence=1))
    provider.cancel_event("evt1", spec(sequence=2))
    provider.cancel_event("evt1", spec(sequence=2))  # already deleted by the recruiter: fine

    update, cancel, gone = mock.requests
    assert update.method == "PATCH" and update.url.path.endswith("/events/evt1")
    assert dict(update.url.params) == {"sendUpdates": "all"}
    assert cancel.method == "DELETE" and dict(cancel.url.params) == {"sendUpdates": "all"}
    assert gone.method == "DELETE"


def test_google_free_busy_reads_the_busy_periods(apps):
    mock = Mock(ok(recorded("google_freebusy.json")))
    provider = GoogleCalendarProvider(mock.client, tokens(GOOGLE, mock))

    busy = provider.free_busy(
        datetime(2026, 10, 14, tzinfo=UTC), datetime(2026, 10, 15, tzinfo=UTC)
    )

    assert mock.requests[0].url.path == "/calendar/v3/freeBusy"
    assert mock.body() == {
        "timeMin": "2026-10-14T00:00:00+00:00",
        "timeMax": "2026-10-15T00:00:00+00:00",
        "items": [{"id": "primary"}],
    }
    assert [(b.start.hour, b.end.hour) for b in busy] == [(15, 16), (19, 20)]


def test_a_rejected_token_is_refreshed_once_and_then_the_call_is_retried(apps):
    mock = Mock(
        ok({"error": {"code": 401, "message": "Invalid Credentials"}}, 401),
        ok({"access_token": "second-at", "expires_in": 3600}),
        ok(recorded("google_event_created.json")),
    )
    source = tokens(GOOGLE, mock)
    provider = GoogleCalendarProvider(mock.client, source)

    provider.create_event(spec())

    assert [
        r.headers.get("Authorization")
        for r in mock.requests
        if "googleapis.com/calendar" in str(r.url)
    ] == [
        "Bearer at-1",
        "Bearer second-at",
    ]
    assert source.changed


@pytest.mark.parametrize(
    ("status", "payload", "reauthorize", "retryable"),
    [
        (401, {}, True, False),
        (403, {"error": {"message": "Forbidden"}}, True, False),
        (403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}, False, True),
        (429, {}, False, True),
        (500, {}, False, True),
        (400, {"error": {"message": "Invalid value for: attendee"}}, False, False),
    ],
)
def test_calendar_errors_are_classified_for_the_recruiter(
    apps, status, payload, reauthorize, retryable
):
    answers = [ok(payload, status)]
    if status == 401:  # refreshed once, then refused again
        answers = [
            ok(payload, 401),
            ok({"access_token": "x", "expires_in": 3600}),
            ok(payload, 401),
        ]
    mock = Mock(*answers)
    provider = GoogleCalendarProvider(mock.client, tokens(GOOGLE, mock))

    with pytest.raises(CalendarError) as caught:
        provider.create_event(spec())

    assert caught.value.reauthorize is reauthorize and caught.value.retryable is retryable
    if status == 400:
        assert "Invalid value for: attendee" in caught.value.message


def test_a_network_failure_is_retryable(apps):
    def boom(request):
        raise httpx.ConnectError("no route")

    mock = Mock(boom)
    provider = GoogleCalendarProvider(mock.client, tokens(GOOGLE, mock))

    with pytest.raises(CalendarError) as caught:
        provider.create_event(spec())

    assert caught.value.retryable


# --- Microsoft Graph -------------------------------------------------------------------------


def test_graph_create_builds_the_documented_request_and_reads_the_event(apps):
    mock = Mock(ok(recorded("microsoft_event_created.json"), 201))
    provider = MicrosoftGraphProvider(
        mock.client, tokens(MICROSOFT, mock), "primary", "olivia@agency.example"
    )

    result = provider.create_event(spec())

    request = mock.requests[0]
    assert (
        request.method == "POST"
        and str(request.url) == "https://graph.microsoft.com/v1.0/me/events"
    )
    assert request.headers["Authorization"] == "Bearer at-1"
    assert request.headers["Prefer"] == 'outlook.timezone="UTC"'
    body = mock.body()
    assert body["subject"] == "Interview: Ravi Kumar - Senior Java Developer"
    assert body["start"] == {"dateTime": "2026-10-14T19:00:00", "timeZone": "UTC"}
    assert body["attendees"] == [
        {
            "emailAddress": {"address": "priya@contoso.example", "name": "Priya Shah"},
            "type": "required",
        }
    ]
    assert body["body"] == {
        "contentType": "text",
        "content": "Video interview with Ravi Kumar.\n\nJoin: https://meet.example.com/abc",
    }
    assert body["transactionId"] == "0f3a9c1d2b4e4c6f8a7b1c2d3e4f5a6b"
    assert result.external_id == "AAMkAGI2THVSAAA=" and result.notified == (
        "priya@contoso.example",
    )


def test_graph_uses_the_chosen_calendars_events_url(apps):
    mock = Mock(ok({"id": "x"}, 201))
    provider = MicrosoftGraphProvider(mock.client, tokens(MICROSOFT, mock), "AQMk/cal id=")

    provider.create_event(spec())

    assert mock.requests[0].url.raw_path == b"/v1.0/me/calendars/AQMk%2Fcal%20id%3D/events"


def test_graph_update_cancel_and_the_fallback_to_delete(apps):
    mock = Mock(
        ok({}),
        httpx.Response(202),  # cancel with attendees
        ok({"error": {"code": "ErrorCannotCancelEvent", "message": "not a meeting"}}, 400),
        httpx.Response(204),  # ...so the event is deleted
        httpx.Response(404, json={"error": {"code": "ErrorItemNotFound"}}),
    )
    provider = MicrosoftGraphProvider(mock.client, tokens(MICROSOFT, mock))

    provider.update_event("evt/1", spec(sequence=1))
    provider.cancel_event("evt/1", spec(sequence=2))
    provider.cancel_event("evt/1", spec(sequence=2))
    provider.cancel_event("evt/1", spec(attendees=()))  # no attendees: nothing to cancel, delete

    update, cancel, retry_cancel, delete, gone_delete = mock.requests
    assert update.method == "PATCH" and update.url.raw_path == b"/v1.0/me/events/evt%2F1"
    assert cancel.method == "POST" and cancel.url.raw_path == b"/v1.0/me/events/evt%2F1/cancel"
    assert json.loads(cancel.content) == {"Comment": "This interview was cancelled."}
    assert retry_cancel.url.path.endswith("/cancel") and delete.method == "DELETE"
    assert gone_delete.method == "DELETE"


def test_graph_get_schedule_reads_busy_items_and_skips_free(apps):
    mock = Mock(ok(recorded("microsoft_schedule.json")))
    provider = MicrosoftGraphProvider(
        mock.client, tokens(MICROSOFT, mock), "primary", "olivia@agency.example"
    )

    busy = provider.free_busy(
        datetime(2026, 10, 14, tzinfo=UTC), datetime(2026, 10, 15, tzinfo=UTC)
    )

    assert mock.requests[0].url.path == "/v1.0/me/calendar/getSchedule"
    assert mock.body()["schedules"] == ["olivia@agency.example"]
    assert [(b.start.hour, b.end.hour) for b in busy] == [
        (19, 20),
        (22, 22),
    ]  # the free item is left out


def test_graph_errors_are_classified_like_google_s(apps):
    for status, reauthorize, retryable in (
        (403, True, False),
        (503, False, True),
        (429, False, True),
    ):
        mock = Mock(ok({"error": {"code": "x", "message": "m"}}, status))
        provider = MicrosoftGraphProvider(mock.client, tokens(MICROSOFT, mock))
        with pytest.raises(CalendarError) as caught:
            provider.create_event(spec())
        assert (caught.value.reauthorize, caught.value.retryable) == (reauthorize, retryable)
