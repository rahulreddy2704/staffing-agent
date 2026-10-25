"""Every requirement source is an adapter here (CLAUDE.md rule 16), registered by its adapter
kind and provider. Adding a source means one adapter class and one line below."""

from typing import Any

from app.modules.sources.adapters.base import AdapterConfig, SourceAdapter, SourceConfigError
from app.modules.sources.adapters.dice import DiceAdapter
from app.modules.sources.adapters.email_inbox import EmailInboxAdapter
from app.modules.sources.adapters.indeed import IndeedAdapter
from app.modules.sources.adapters.linkedin import LinkedInAdapter
from app.modules.sources.adapters.public_site import PublicSiteAdapter
from app.modules.sources.models import AdapterKind, Provider

REGISTRY: dict[tuple[AdapterKind, Provider], type[Any]] = {
    (AdapterKind.EMAIL_INBOX, Provider.IMAP): EmailInboxAdapter,
    (AdapterKind.DICE, Provider.APIFY): DiceAdapter,
    (AdapterKind.INDEED, Provider.THEIRSTACK): IndeedAdapter,
    (AdapterKind.LINKEDIN, Provider.THEIRSTACK): LinkedInAdapter,
    (AdapterKind.PUBLIC_SITE, Provider.SCRAPLING): PublicSiteAdapter,
}


def adapter_class(kind: AdapterKind, provider: Provider) -> type[Any]:
    try:
        return REGISTRY[(kind, provider)]
    except KeyError:
        raise SourceConfigError(f"{kind.value} sources can't use {provider.value}.") from None


def validate_config(kind: AdapterKind, provider: Provider, config: dict[str, Any]) -> AdapterConfig:
    """The adapter's settings model for `config` (raises pydantic.ValidationError)."""
    model: type[AdapterConfig] = adapter_class(kind, provider).CONFIG
    return model.model_validate(config)


def build(
    kind: AdapterKind,
    provider: Provider,
    config: dict[str, Any],
    secret: str | None,
    cursor: dict[str, Any],
) -> SourceAdapter:
    cls = adapter_class(kind, provider)
    adapter: SourceAdapter = cls(validate_config(kind, provider, config), secret, cursor)
    return adapter
