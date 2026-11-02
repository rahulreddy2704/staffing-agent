import pytest
from pydantic import ValidationError

from app.core.config import Settings

SAFE_PRODUCTION = {
    "environment": "production",
    "secret_key": "x" * 40,
    "cookie_secure": True,
    "email_backend": "sendgrid",
    "web_app_url": "https://app.staffpilot.example",
    "database_url": "postgresql+psycopg://staffpilot_app:pw@db/staffpilot",
    "database_admin_url": "postgresql+psycopg://staffpilot:pw@db/staffpilot",
    "storage_backend": "s3",
    "s3_bucket": "staffpilot-files",
    "secrets_encryption_key": "k" * 40,
    "inbound_email_domain": "inbound.staffpilot.example",
    "outreach_email_from": "outreach@staffpilot.example",
    "sendgrid_api_key": "SG.key",
    "signup_code": "c" * 20,
    "sms_backend": "twilio",
    "twilio_account_sid": "AC1",
    "twilio_auth_token": "t",
    "inbound_sms_secret": "s" * 40,
    "ats_use_fakes": False,
    "stripe_secret_key": "sk_live_test",
    "stripe_webhook_secret": "whsec_test",
    "security_alert_email": "alerts@staffpilot.example",
}


def test_environment_must_be_set(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    with pytest.raises(ValidationError, match="environment"):
        Settings(_env_file=None)


def test_safe_production_settings_are_accepted():
    assert Settings(_env_file=None, **SAFE_PRODUCTION).environment == "production"


@pytest.mark.parametrize(
    "override,message",
    [
        ({"secret_key": "dev-only-insecure-secret-key-change-me"}, "SECRET_KEY"),
        ({"secret_key": "short"}, "SECRET_KEY"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"ats_use_fakes": True}, "ATS_USE_FAKES"),
        ({"email_backend": "console"}, "EMAIL_BACKEND"),
        ({"web_app_url": "http://app.staffpilot.example"}, "WEB_APP_URL"),
        ({"database_url": SAFE_PRODUCTION["database_admin_url"]}, "DATABASE_URL"),
        ({"storage_backend": "local"}, "STORAGE_BACKEND"),
        ({"s3_bucket": None}, "S3_BUCKET"),
        ({"inbound_webhook_secret": "short"}, "INBOUND_WEBHOOK_SECRET"),
        ({"secrets_encryption_key": None}, "SECRETS_ENCRYPTION_KEY"),
        ({"secrets_encryption_key": "short"}, "SECRETS_ENCRYPTION_KEY"),
        ({"inbound_sms_secret": None}, "INBOUND_SMS_SECRET"),
        ({"twilio_auth_token": None}, "TWILIO_AUTH_TOKEN"),
        ({"sms_backend": "console"}, "SMS_BACKEND=console"),
        ({"sendgrid_api_key": None}, "SENDGRID_API_KEY"),
        ({"signup_code": None}, "SIGNUP_CODE"),
        ({"signup_code": "too-short"}, "SIGNUP_CODE"),
        ({"inbound_email_domain": "inbound.staffpilot.local"}, "INBOUND_EMAIL_DOMAIN"),
        ({"outreach_email_from": "outreach@staffpilot.local"}, "OUTREACH_EMAIL_FROM"),
        ({"auth_rate_limit_per_minute": 21}, "AUTH_RATE_LIMIT_PER_MINUTE"),
        ({"security_alert_email": None}, "SECURITY_ALERT_EMAIL"),
        # Without a Stripe key every agency gets an unlimited internal plan (billing/state.py).
        ({"stripe_secret_key": None, "stripe_webhook_secret": None}, "STRIPE_SECRET_KEY"),
    ],
)
def test_production_refuses_unsafe_settings(override, message):
    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None, **(SAFE_PRODUCTION | override))


def test_production_accepts_the_default_auth_rate_limit():
    settings = Settings(_env_file=None, **(SAFE_PRODUCTION | {"auth_rate_limit_per_minute": 20}))
    assert settings.auth_rate_limit_per_minute == 20


def test_the_e2e_stack_may_raise_the_auth_rate_limit_outside_production(monkeypatch):
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "600")
    assert Settings(_env_file=None, environment="development").auth_rate_limit_per_minute == 600


def test_cors_origins_accept_a_comma_separated_list(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000, https://app.example.com")
    assert Settings(_env_file=None, environment="test").cors_origins == [
        "http://localhost:3000",
        "https://app.example.com",
    ]


def test_requirement_fresh_days_defaults_to_14_and_reads_the_env(monkeypatch):
    monkeypatch.delenv("REQUIREMENT_FRESH_DAYS", raising=False)
    assert Settings(_env_file=None, environment="test").requirement_fresh_days == 14
    monkeypatch.setenv("REQUIREMENT_FRESH_DAYS", "21")
    assert Settings(_env_file=None, environment="test").requirement_fresh_days == 21


def test_db_app_role_must_be_a_plain_identifier():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="test", db_app_role='app"; DROP TABLE users; --')
