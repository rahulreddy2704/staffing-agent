"""Sentry: off without a DSN, and nothing from a request body, header, URL or local reaches it."""

import sentry_sdk

from app.core.config import get_settings
from app.core.monitoring import init_monitoring, scrub


def test_monitoring_is_off_without_a_dsn(monkeypatch):
    monkeypatch.setattr(get_settings(), "sentry_dsn", None)

    assert init_monitoring(get_settings()) is False


def test_request_bodies_headers_urls_and_breadcrumbs_are_dropped():
    event = {
        "request": {
            "method": "POST",
            "url": "https://app.example/api/v1/screens/secret-token",
            "data": {"resume_text": "Jane Doe, SSN 123-45-6789"},
            "headers": {"authorization": "Bearer abc"},
            "query_string": "token=secret",
        },
        "breadcrumbs": {"values": [{"message": "resume text"}]},
        "extra": {"candidate": "Jane"},
        "contexts": {"os": {"name": "Linux"}},
    }

    result = scrub(event)

    assert result["request"] == {"method": "POST"}
    assert "breadcrumbs" not in result and "extra" not in result and "contexts" not in result


def test_validation_messages_that_echo_input_are_replaced():
    event = {
        "exception": {
            "values": [
                {
                    "type": "ValidationError",
                    "value": "1 validation error for Candidate: 123-45-6789",
                },
                {"type": "KeyError", "value": "missing key"},
            ]
        }
    }

    values = [v["value"] for v in scrub(event)["exception"]["values"]]

    assert values == ["[scrubbed]", "missing key"]


def test_init_sets_the_privacy_options(monkeypatch):
    monkeypatch.setattr(get_settings(), "sentry_dsn", "https://public@example.invalid/1")
    try:
        assert init_monitoring(get_settings()) is True
        options = sentry_sdk.get_client().options
        assert options["data_collection"]["user_info"] is False
        assert options["data_collection"]["gen_ai"] == {"inputs": False, "outputs": False}
        assert options["data_collection"]["stack_frame_variables"] is False
        assert options["include_local_variables"] is False
        assert options["before_send"] is scrub
    finally:
        sentry_sdk.get_client().close()
        sentry_sdk.init()  # back to the no-op client for other tests
