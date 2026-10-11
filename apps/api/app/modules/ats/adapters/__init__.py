"""ATS adapter factory."""

from typing import Any

from app.core.config import get_settings
from app.core.secrets import SecretUnreadableError, decrypt_secret
from app.modules.ats.adapters.base import ATSAdapter, ATSConfigError
from app.modules.ats.adapters.fakes import FakeBullhorn, FakeCeipal, FakeJobDiva
from app.modules.ats.models import ATSProvider


def build_adapter(
    provider: ATSProvider, config: dict[str, Any], secret_encrypted: bytes | None
) -> ATSAdapter:
    """Build an ATS adapter from stored configuration and encrypted secret."""
    settings = get_settings()
    use_fake = settings.ats_use_fakes

    secret: str | None = None
    if secret_encrypted and len(secret_encrypted) > 0:
        try:
            secret = decrypt_secret(secret_encrypted)
        except SecretUnreadableError as e:
            raise ATSConfigError(
                "Stored credentials can't be decrypted (encryption key changed)"
            ) from e

    if provider == ATSProvider.BULLHORN:
        if use_fake:
            return FakeBullhorn(config, secret)
        from app.modules.ats.adapters.bullhorn import Bullhorn

        return Bullhorn(config, secret)
    elif provider == ATSProvider.CEIPAL:
        if use_fake:
            return FakeCeipal(config, secret)
        from app.modules.ats.adapters.ceipal import Ceipal

        return Ceipal(config, secret)
    elif provider == ATSProvider.JOBDIVA:
        if use_fake:
            return FakeJobDiva(config, secret)
        from app.modules.ats.adapters.jobdiva import JobDiva

        return JobDiva(config, secret)
    else:
        raise ATSConfigError(f"Unknown ATS provider: {provider}")


def catalog() -> list[dict[str, Any]]:
    """List available ATS providers."""
    adapters = [
        {"provider": "bullhorn", "label": "Bullhorn", "secret_label": "API Token"},
        {"provider": "ceipal", "label": "Ceipal", "secret_label": "API Key"},
        {"provider": "jobdiva", "label": "JobDiva", "secret_label": "API Token"},
    ]
    if get_settings().ats_use_fakes:
        adapters = [
            {"provider": "bullhorn", "label": "Bullhorn (Test)", "secret_label": "API Token"},
            {"provider": "ceipal", "label": "Ceipal (Test)", "secret_label": "API Key"},
            {"provider": "jobdiva", "label": "JobDiva (Test)", "secret_label": "API Token"},
        ]
    return adapters


__all__ = ["build_adapter", "catalog", "ATSProvider", "ATSAdapter"]
