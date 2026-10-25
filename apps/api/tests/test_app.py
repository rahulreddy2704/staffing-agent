"""App-level behavior: health check, CORS, and that no endpoint skips authentication."""

import re
import uuid

import redis

from tests.support import API

PUBLIC_ENDPOINTS = {
    ("GET", f"{API}/health"),
    ("GET", f"{API}/health/ready"),
    ("POST", f"{API}/auth/signup"),
    ("POST", f"{API}/auth/login"),
    ("POST", f"{API}/auth/logout"),
    ("POST", f"{API}/invites/preview"),
    ("POST", f"{API}/invites/accept"),
    # Reset links an admin made: the derived token is the key (auth/accounts.py).
    ("POST", f"{API}/password-resets/preview"),
    ("POST", f"{API}/password-resets/complete"),
    # SendGrid Inbound Parse can't sign in; the secret in the path guards it (jobs/router.py).
    ("POST", f"{API}/inbound/email/{{secret}}"),
    # Twilio webhooks: the path secret and Twilio's signature guard them (outreach/router.py).
    ("POST", f"{API}/inbound/sms/{{secret}}"),
    ("POST", f"{API}/inbound/sms-status/{{secret}}"),
    # Email unsubscribe links: the random thread token is the key (CAN-SPAM one-click).
    ("GET", f"{API}/unsubscribe/{{token}}"),
    ("POST", f"{API}/unsubscribe/{{token}}"),
    # Pre-screen chats: the random screen token is the key.
    ("GET", f"{API}/screens/{{token}}"),
    ("POST", f"{API}/screens/{{token}}/answers"),
    # Stripe webhooks: signature-checked.
    ("POST", f"{API}/billing/webhook"),
    # Interview scheduling: the candidate's pick-a-time page, keyed by the random offer token.
    ("GET", f"{API}/schedule/{{token}}"),
    ("POST", f"{API}/schedule/{{token}}/book"),
    ("POST", f"{API}/schedule/{{token}}/reschedule"),
    ("POST", f"{API}/schedule/{{token}}/cancel"),
    ("POST", f"{API}/schedule/{{token}}/other-times"),
    ("GET", f"{API}/schedule/{{token}}/calendar.ics"),
    # Consultant confirmation links: the random token is the key.
    ("GET", f"{API}/confirm/{{token}}"),
    ("POST", f"{API}/confirm/{{token}}/answers"),
    ("GET", f"{API}/availability/{{token}}"),
    ("POST", f"{API}/availability/{{token}}"),
}


def test_health_reports_the_database(client):
    response = client.get(f"{API}/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"


def test_readiness_needs_the_database_and_redis(client, monkeypatch):
    monkeypatch.setattr(redis.Redis, "ping", lambda self: True)
    response = client.get(f"{API}/health/ready")
    assert response.status_code == 200
    assert (response.json()["database"], response.json()["redis"]) == ("ok", "ok")

    def down(self):
        raise redis.ConnectionError("refused")

    monkeypatch.setattr(redis.Redis, "ping", down)
    response = client.get(f"{API}/health/ready")
    assert response.status_code == 503
    assert response.json()["redis"] == "unavailable"


def test_cors_allows_only_configured_origins(client):
    preflight = {"Access-Control-Request-Method": "GET"}
    allowed = client.options(
        f"{API}/auth/me", headers=preflight | {"Origin": "http://localhost:3000"}
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert allowed.headers["access-control-allow-credentials"] == "true"
    denied = client.options(
        f"{API}/auth/me", headers=preflight | {"Origin": "https://evil.example"}
    )
    assert "access-control-allow-origin" not in denied.headers


def test_every_non_public_endpoint_requires_a_session(client):
    """Guards every future endpoint too: anything not listed as public must return 401."""
    checked = []
    for path, operations in client.app.openapi()["paths"].items():
        for method in operations:
            key = (method.upper(), path)
            if key in PUBLIC_ENDPOINTS:
                continue
            url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)
            response = client.request(method.upper(), url, json={})
            assert response.status_code == 401, f"{key} returned {response.status_code}"
            checked.append(key)
    assert len(checked) >= 7
