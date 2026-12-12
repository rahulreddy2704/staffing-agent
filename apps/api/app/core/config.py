"""Application settings, read from environment variables (and a .env file in development)."""

import re
import uuid
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_SECRET_KEY = "dev-only-insecure-secret-key-change-me"
# Production refuses a higher limit. The e2e stack raises it through E2E_AUTH_RATE_LIMIT_PER_MINUTE.
DEFAULT_AUTH_RATE_LIMIT = 20


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # apps/api/.env first, then the repo-root .env when running from apps/api.
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # `ANTHROPIC_API_KEY=` in .env means "not set"
        extra="ignore",
    )

    # Required, so a deployment can't silently run with development defaults. The production
    # Docker image sets it to "production"; docker-compose and .env.example say "development".
    environment: Literal["development", "test", "production"]
    log_level: str = "INFO"

    # Postgres. The API and worker connect as a restricted role that row-level security
    # applies to; migrations and test setup use the table owner ("admin") connection.
    database_url: str = (
        "postgresql+psycopg://staffpilot_app:staffpilot_app@localhost:5432/staffpilot"
    )
    database_admin_url: str = "postgresql+psycopg://staffpilot:staffpilot@localhost:5432/staffpilot"
    db_app_role: str = "staffpilot_app"

    redis_url: str = "redis://localhost:6379/0"
    celery_task_always_eager: bool = False

    # Auth. The default key is public and only accepted outside production.
    secret_key: SecretStr = SecretStr(DEV_SECRET_KEY)
    access_token_ttl_minutes: int = Field(default=720, ge=5, le=60 * 24 * 30)
    session_cookie_name: str = "sp_session"
    cookie_secure: bool = False
    invite_ttl_days: int = Field(default=7, ge=1, le=30)
    # Abuse limits on invite email (rate limiting in general comes with C13).
    invite_resend_cooldown_seconds: int = Field(default=60, ge=0)
    invite_daily_limit: int = Field(default=50, ge=1)
    # Whether a new agency starts with the Recruitment features (jobs, outreach, inbox, pre-screen,
    # submittals) on. Off while the product is bench-first; owners and admins can switch it on.
    new_agency_recruitment_enabled: bool = False
    # Invite-only signup: when set, creating an agency needs this access code. Production
    # requires it, so a public deployment is never open to anyone.
    signup_code: SecretStr | None = None
    # Login and signup attempts allowed per client IP per minute, each (core/limits.py).
    auth_rate_limit_per_minute: int = Field(default=DEFAULT_AUTH_RATE_LIMIT, ge=1)
    # Sentry error reporting (Render's SENTRY_DSN). Unset: nothing is sent.
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    # Proxies in front of the API that append to X-Forwarded-For (Render's edge is 1). The client
    # IP is the entry this many hops from the right; anything to its left was sent by the client.
    trusted_proxy_hops: int = Field(default=1, ge=0, le=5)
    # Requests per client IP per minute across the whole API (webhooks and inbound mail excepted).
    api_rate_limit_per_minute: int = Field(default=600, ge=1)
    # ClamAV daemon for resume uploads. Unset: uploads are not scanned (development).
    clamav_host: str | None = None
    clamav_port: int = Field(default=3310, ge=1, le=65535)
    clamav_timeout_seconds: float = Field(default=20, gt=0, le=120)
    # Shown in the web app's footers and legal pages and in "contact support" messages.
    support_email: str | None = None
    business_name: str | None = None

    # Web app (invite links point here) and browsers allowed to call the API directly.
    web_app_url: str = "http://localhost:3000"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    # Email
    email_backend: Literal["console", "sendgrid"] = "console"
    email_from: str = "StaffPilot <no-reply@staffpilot.local>"
    # Operations alerts (failed sign-in bursts, forged webhooks, usage at 80%) go here: any
    # mailbox the company reads, such as a Gmail or Outlook address or a shared alias.
    security_alert_email: str | None = None
    sendgrid_api_key: SecretStr | None = None

    # LLM (all calls go through app/ai/llm.py)
    anthropic_api_key: SecretStr | None = None
    llm_model: str = "claude-haiku-5-5"
    llm_timeout_seconds: float = Field(default=120.0, gt=0)
    llm_max_retries: int = Field(default=3, ge=0, le=10)
    llm_refusal_fallback: bool = True
    # Optional model for ranking match candidates, which has a 10-second budget; a faster model
    # than LLM_MODEL helps. Unset uses LLM_MODEL.
    llm_rerank_model: str | None = None

    # File storage (resumes, CSV imports). `local` keeps files under STORAGE_LOCAL_DIR, which
    # the API and worker must share; production uses `s3` (AWS S3, Cloudflare R2, MinIO).
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_dir: str = "var/storage"
    s3_bucket: str | None = None
    s3_region: str | None = None
    s3_endpoint_url: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: SecretStr | None = None

    # Embeddings (all calls go through app/ai/embeddings.py). Without a key, candidates are
    # not embedded and C3 matching falls back to filters.
    voyage_api_key: SecretStr | None = None
    embedding_model: str = "voyage-4"

    # Job orders by email (SendGrid Inbound Parse): each agency forwards to
    # jobs+<agency token>@INBOUND_EMAIL_DOMAIN, and SendGrid posts each message to
    # /api/v1/inbound/email/<INBOUND_WEBHOOK_SECRET>. Without the secret the webhook is off.
    inbound_email_domain: str = "inbound.staffpilot.local"
    inbound_webhook_secret: SecretStr | None = None
    inbound_daily_limit: int = Field(default=200, ge=1)

    # Encrypts credentials agencies store in the app (BS1 source passwords and API keys).
    # Development derives a key from SECRET_KEY; production needs its own. Changing it makes
    # stored credentials unreadable, so they must be entered again.
    secrets_encryption_key: SecretStr | None = None

    # Bench requirements (BS2): a requirement leaves the feed this many days after it was
    # posted (or received, when the posting has no date).
    requirement_fresh_days: int = Field(default=14, ge=1, le=90)
    # BS8 gate: how long a rejected posting's decision record is kept before the purge deletes it.
    gate_reject_ttl_days: int = Field(default=7, ge=1, le=90)

    # ATS integrations (C11): fake adapters instead of real ones, for testing without credentials.
    ats_use_fakes: bool = False

    # ADR 029: the Dice (Apify) adapter runs only for these agencies, comma-separated ids. Empty
    # means no agency may run it. Operator-set only: agency admins cannot change it.
    apify_dice_allowed_agency_ids: Annotated[list[uuid.UUID], NoDecode] = []

    # Outreach (C4). Texts go through Twilio from each agency's own number (set on the
    # Outreach settings page); `console` logs them instead. Twilio posts incoming texts and
    # delivery updates to /api/v1/inbound/sms/<INBOUND_SMS_SECRET> (and .../sms-status/...),
    # signed with TWILIO_AUTH_TOKEN. Without the secret those webhooks are off.
    sms_backend: Literal["console", "twilio"] = "console"
    twilio_account_sid: str | None = None
    twilio_auth_token: SecretStr | None = None
    inbound_sms_secret: SecretStr | None = None
    # The API's public URL as Twilio and mail clients see it (webhook signatures, one-click
    # unsubscribe). Unset uses WEB_APP_URL, which forwards /api/* to the API.
    public_api_url: str | None = None
    # Outreach email is sent from this address under the recruiter's name. Replies go to
    # reply+<token>@INBOUND_EMAIL_DOMAIN, which the inbound email webhook routes to the thread.
    outreach_email_from: str = "outreach@staffpilot.local"
    # Optional faster model for personalizing messages and classifying replies. Unset uses
    # LLM_MODEL.
    llm_outreach_model: str | None = None

    # Billing (C12). Without STRIPE_SECRET_KEY an agency is on an unlimited internal plan, so
    # development and tests behave as before. Stripe posts events to /api/v1/billing/webhook,
    # signed with STRIPE_WEBHOOK_SECRET (the endpoint's `whsec_...` secret); without it the
    # webhook is off. Each plan is one recurring per-seat Stripe Price (quantity = seats).
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    stripe_webhook_tolerance_seconds: int = Field(default=300, ge=30, le=3600)
    stripe_price_starter: str | None = None
    stripe_price_team: str | None = None
    stripe_price_agency: str | None = None
    # A new agency's trial: days from signup, and what it may use during it.
    billing_trial_days: int = Field(default=14, ge=0, le=90)
    billing_trial_seats: int = Field(default=5, ge=1, le=100)
    billing_trial_sms_segments: int = Field(default=100, ge=0)
    billing_trial_ai_calls: int = Field(default=500, ge=0)
    # Interview scheduling (C8). A recruiter can connect Google Calendar or Outlook once the
    # agency's own OAuth app is set up (client id and secret for each); without them, interview
    # invites are emailed as .ics files. Register this redirect URI with each provider:
    # <PUBLIC_API_URL, or WEB_APP_URL>/api/v1/calendar/callback/google (or .../microsoft).
    google_calendar_client_id: str | None = None
    google_calendar_client_secret: SecretStr | None = None
    microsoft_calendar_client_id: str | None = None
    microsoft_calendar_client_secret: SecretStr | None = None
    # "common" accepts work and personal accounts; use a tenant id to limit sign-in to one.
    microsoft_calendar_tenant: str = "common"

    @property
    def api_public_url(self) -> str:
        return (self.public_api_url or self.web_app_url).rstrip("/")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("apify_dice_allowed_agency_ids", mode="before")
    @classmethod
    def _split_agency_ids(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("db_app_role")
    @classmethod
    def _plain_identifier(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", value):
            raise ValueError("must be a plain lowercase Postgres identifier")
        return value

    @model_validator(mode="after")
    def _production_safety(self) -> "Settings":
        if self.environment != "production":
            return self
        key = self.secret_key.get_secret_value()
        problems = []
        if self.ats_use_fakes:
            problems.append("ATS_USE_FAKES must be false in production")
        if key == DEV_SECRET_KEY or len(key) < 32:
            problems.append("SECRET_KEY must be a random value of at least 32 characters")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true")
        if self.email_backend == "console":
            problems.append("EMAIL_BACKEND=console would only log invite links, not send them")
        elif self.sendgrid_api_key is None:
            problems.append("EMAIL_BACKEND=sendgrid requires SENDGRID_API_KEY")
        signup_code = self.signup_code
        if signup_code is None or len(signup_code.get_secret_value()) < 16:
            problems.append("SIGNUP_CODE must be set (16+ characters) so signup is invite-only")
        if not self.web_app_url.startswith("https://"):
            problems.append("WEB_APP_URL must be https")
        if self.database_url == self.database_admin_url:
            problems.append("DATABASE_URL must use the restricted app role, not the owner")
        if self.auth_rate_limit_per_minute > DEFAULT_AUTH_RATE_LIMIT:
            problems.append(
                "AUTH_RATE_LIMIT_PER_MINUTE must not exceed "
                f"{DEFAULT_AUTH_RATE_LIMIT} in production"
            )
        secret = self.inbound_webhook_secret
        if secret is not None and len(secret.get_secret_value()) < 32:
            problems.append("INBOUND_WEBHOOK_SECRET must be a random value of 32+ characters")
        encryption_key = self.secrets_encryption_key
        if encryption_key is None or len(encryption_key.get_secret_value()) < 32:
            problems.append("SECRETS_ENCRYPTION_KEY must be a random value of 32+ characters")
        sms_secret = self.inbound_sms_secret
        if sms_secret is not None and len(sms_secret.get_secret_value()) < 32:
            problems.append("INBOUND_SMS_SECRET must be a random value of 32+ characters")
        if self.sms_backend == "console":
            problems.append("SMS_BACKEND=console would only log texts, not send them")
        if self.sms_backend == "twilio" and not (
            self.twilio_account_sid and self.twilio_auth_token
        ):
            problems.append("SMS_BACKEND=twilio requires TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN")
        if self.sms_backend == "twilio" and sms_secret is None:
            # Without it the Twilio webhooks are off, so STOP replies would never arrive.
            problems.append("SMS_BACKEND=twilio requires INBOUND_SMS_SECRET")
        if self.public_api_url and not self.public_api_url.startswith("https://"):
            problems.append("PUBLIC_API_URL must be https")
        if self.stripe_secret_key is None:
            # Without it billing.state gives every agency an unlimited internal plan, so AI and
            # SMS spend has no ceiling.
            problems.append("STRIPE_SECRET_KEY must be set so usage limits apply")
        if self.stripe_secret_key is not None and self.stripe_webhook_secret is None:
            # Without it a paid subscription would never reach the agency's account.
            problems.append("STRIPE_SECRET_KEY requires STRIPE_WEBHOOK_SECRET")
        if self.inbound_email_domain.endswith(".local"):
            # Reply-To and the mailto unsubscribe use it, so replies would go nowhere.
            problems.append("INBOUND_EMAIL_DOMAIN must be the real domain that receives replies")
        if not self.security_alert_email:
            problems.append(
                "SECURITY_ALERT_EMAIL must be set so failed sign-ins and forged webhooks are "
                "reported"
            )
        if self.outreach_email_from.endswith(".local"):
            problems.append("OUTREACH_EMAIL_FROM must be an address on a real domain")
        if self.storage_backend == "local":
            problems.append("STORAGE_BACKEND=local keeps resumes on one container's disk; use s3")
        elif not self.s3_bucket:
            problems.append("STORAGE_BACKEND=s3 requires S3_BUCKET")
        if problems:
            raise ValueError("Unsafe production settings: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
