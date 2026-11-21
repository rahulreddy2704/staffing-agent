"""Requirement sources: settings, connection tests, manual runs, run history and the raw
postings they fetched. No HTTP here. Runs themselves are in runner.py (Celery tasks)."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import UnionType
from typing import Any, Union, get_args, get_origin

import annotated_types
from pydantic import BaseModel, SecretStr, ValidationError
from pydantic_core import PydanticUndefined
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError

from app.core.errors import ConflictError, DomainError, NotFoundError, TooManyRequestsError
from app.core.secrets import SecretUnreadableError, decrypt_secret, encrypt_secret
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.integrations.errors import IntegrationError
from app.modules.matching.bench import marketable_condition
from app.modules.requirements import gate_settings
from app.modules.sources import adapters, keywords
from app.modules.sources.adapters.base import SourceConfigError
from app.modules.sources.models import (
    RawPosting,
    RunStatus,
    RunTrigger,
    Source,
    SourceDailyStats,
    SourceRun,
)
from app.modules.sources.schemas import (
    CatalogAdapterOut,
    CatalogFieldOut,
    GateSourceOut,
    PullSummaryOut,
    SourceCreateIn,
    SourceUpdateIn,
)

# A manual run right after another one would only pay the provider twice for the same results.
MANUAL_COOLDOWN = timedelta(minutes=2)
# Changing any of these points the source at another mailbox, whose UIDs mean something else.
MAILBOX_FIELDS = ("host", "port", "username", "folder")
RUNS_SHOWN = 20


@dataclass
class PostingFilters:
    source_id: uuid.UUID | None = None
    q: str | None = None
    limit: int = 25
    offset: int = 0


GATE_BREAKDOWN_DAYS = 14


def _now() -> datetime:
    return datetime.now(UTC)


def _get(tenant: TenantContext, source_id: uuid.UUID) -> Source:
    source = tenant.db.get(Source, source_id)
    if source is None:
        raise NotFoundError("Source not found.")
    return source


def _validated_config(source_kind: Any, provider: Any, config: dict[str, Any]) -> dict[str, Any]:
    try:
        return adapters.validate_config(source_kind, provider, config).model_dump(mode="json")
    except SourceConfigError as exc:
        raise DomainError(exc.message) from None
    except ValidationError as exc:
        error = exc.errors()[0]
        where = ".".join(str(part) for part in error["loc"]) or "settings"
        raise DomainError(f"{where}: {error['msg']}") from None


def _plain(secret: SecretStr | None) -> str | None:
    return secret.get_secret_value() if secret is not None else None


def _secret_label(source: Source) -> str:
    label: str = adapters.adapter_class(source.adapter, source.provider).SECRET_LABEL
    return label


def _commit(tenant: TenantContext) -> None:
    try:
        tenant.db.commit()
    except IntegrityError:
        tenant.db.rollback()
        raise ConflictError("A source with that name already exists.") from None


def create_source(tenant: TenantContext, data: SourceCreateIn) -> Source:
    try:
        cls = adapters.adapter_class(data.adapter, data.provider)
    except SourceConfigError as exc:
        raise DomainError(exc.message) from None
    config = _validated_config(data.adapter, data.provider, data.config)
    secret = _plain(data.secret)
    if data.enabled and secret is None and cls.SECRET_LABEL:
        raise DomainError(f"Add the {cls.SECRET_LABEL.lower()} before turning the source on.")
    source = Source(
        id=uuid.uuid4(),
        name=data.name,
        adapter=data.adapter,
        provider=data.provider,
        config=config,
        secret_encrypted=encrypt_secret(secret) if secret else None,
        schedule_minutes=data.schedule_minutes,
        enabled=data.enabled,
        next_run_at=_now() if data.enabled else None,
        created_by_user_id=tenant.user_id,
    )
    tenant.db.add(source)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="source.created",
        entity_type="source",
        entity_id=source.id,
        metadata={"name": source.name, "adapter": source.adapter, "provider": source.provider},
    )
    _commit(tenant)
    return source


def update_source(tenant: TenantContext, source_id: uuid.UUID, data: SourceUpdateIn) -> Source:
    source = _get(tenant, source_id)
    now, changed = _now(), []
    if data.name is not None and data.name != source.name:
        source.name = data.name
        changed.append("name")
    if data.config is not None:
        config = _validated_config(source.adapter, source.provider, data.config)
        if config != source.config:
            if any(config.get(key) != source.config.get(key) for key in MAILBOX_FIELDS):
                source.cursor = {}
            source.config = config
            changed.append("config")
    secret = _plain(data.secret)
    if secret is not None:
        source.secret_encrypted = encrypt_secret(secret)
        changed.append("secret")
        if source.enabled:
            source.next_run_at = now  # try the new credentials soon
    if data.schedule_minutes is not None and data.schedule_minutes != source.schedule_minutes:
        source.schedule_minutes = data.schedule_minutes
        if source.enabled:
            source.next_run_at = (source.last_run_at or now) + timedelta(
                minutes=source.schedule_minutes
            )
        changed.append("schedule_minutes")
    if data.enabled is not None and data.enabled != source.enabled:
        if data.enabled and source.secret_encrypted is None and _secret_label(source):
            raise DomainError(
                f"Add the {_secret_label(source).lower()} before turning the source on."
            )
        source.enabled = data.enabled
        if data.enabled:
            source.next_run_at = now
            source.consecutive_failures = 0
        changed.append("enabled")
    if not changed:
        return source
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="source.updated",
        entity_type="source",
        entity_id=source.id,
        # Field names only: a secret's value never reaches the activity log.
        metadata={"name": source.name, "fields": changed},
    )
    _commit(tenant)
    return source


def delete_source(tenant: TenantContext, source_id: uuid.UUID) -> None:
    source = _get(tenant, source_id)
    has_postings = tenant.db.scalar(
        select(RawPosting.id).where(RawPosting.source_id == source.id).limit(1)
    )
    if has_postings is not None:
        raise ConflictError(
            "This source has postings, so it can't be deleted. Turn it off instead."
        )
    tenant.db.execute(delete(SourceRun).where(SourceRun.source_id == source.id))
    tenant.db.delete(source)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="source.deleted",
        entity_type="source",
        entity_id=source.id,
        metadata={"name": source.name},
    )
    tenant.db.commit()


def test_source(tenant: TenantContext, source_id: uuid.UUID) -> tuple[bool, str]:
    """Try the connection with the saved settings. Nothing is stored."""
    source = _get(tenant, source_id)
    try:
        secret = decrypt_secret(source.secret_encrypted) if source.secret_encrypted else None
        config = keywords.effective_config(tenant.db, source.config)
        adapter = adapters.build(source.adapter, source.provider, config, secret, source.cursor)
        return True, adapter.health_check()
    except (IntegrationError, SourceConfigError) as exc:
        return False, exc.message
    except SecretUnreadableError as exc:
        return False, str(exc)
    except ValidationError:
        return False, "The saved settings are no longer valid. Open the source and save it again."


def queue_run(tenant: TenantContext, source_id: uuid.UUID) -> None:
    from app.modules.sources.tasks import run_source

    source = _get(tenant, source_id)
    if source.last_run_at and _now() - source.last_run_at < MANUAL_COOLDOWN:
        raise TooManyRequestsError("This source just ran. Try again in a couple of minutes.")
    # Nothing is written here, so there's no commit to wait for.
    run_source.delay(
        str(tenant.agency_id), str(source.id), RunTrigger.MANUAL.value, str(tenant.user_id)
    )


def get_source(tenant: TenantContext, source_id: uuid.UUID) -> Source:
    return _get(tenant, source_id)


def list_sources(tenant: TenantContext) -> list[Source]:
    return list(tenant.db.scalars(select(Source).order_by(Source.name)))


def pull_summary(tenant: TenantContext) -> PullSummaryOut:
    sources = list_sources(tenant)
    enabled = [source for source in sources if source.enabled]
    failing = [source for source in enabled if source.last_status == RunStatus.FAILED]
    next_runs = [source.next_run_at for source in enabled if source.next_run_at is not None]
    last_runs = [source.last_run_at for source in sources if source.last_run_at is not None]
    new_this_hour = tenant.db.scalar(
        select(func.count())
        .select_from(RawPosting)
        .where(RawPosting.fetched_at >= _now() - timedelta(hours=1))
    )
    agency = tenant.db.get(Agency, tenant.agency_id)
    return PullSummaryOut(
        running=len(enabled) - len(failing),
        failing=len(failing),
        paused=len(sources) - len(enabled),
        last_pull_at=max(last_runs, default=None),
        next_pull_at=min(next_runs, default=None),
        new_this_hour=new_this_hour or 0,
        gate_mode=gate_settings.load(agency).mode,
        gate=gate_breakdown(tenant, sources),
        bench_empty=not tenant.db.scalar(
            select(func.count()).select_from(Candidate).where(marketable_condition())
        ),
    )


def gate_breakdown(tenant: TenantContext, sources: list[Source]) -> list[GateSourceOut]:
    """Each source's intake gate over the last 14 days: evaluated, passed and the reason for
    each block. This is the view an owner reads in observe mode before turning enforce on."""
    since = (_now() - timedelta(days=GATE_BREAKDOWN_DAYS)).date()
    rows = tenant.db.scalars(select(SourceDailyStats).where(SourceDailyStats.day >= since)).all()
    out: list[GateSourceOut] = []
    for source in sources:
        totals = [row for row in rows if row.source_id == source.id]
        reasons: dict[str, int] = {}
        for row in totals:
            for reason, count in (row.rejected or {}).items():
                reasons[reason] = reasons.get(reason, 0) + count
        out.append(
            GateSourceOut(
                source_id=source.id,
                source_name=source.name,
                days=GATE_BREAKDOWN_DAYS,
                evaluated=sum(row.evaluated for row in totals),
                passed=sum(row.passed for row in totals),
                rejected=reasons,
            )
        )
    return out


def posting_counts(tenant: TenantContext, source_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not source_ids:
        return {}
    rows = tenant.db.execute(
        select(RawPosting.source_id, func.count())
        .where(RawPosting.source_id.in_(source_ids))
        .group_by(RawPosting.source_id)
    ).all()
    return {source_id: count for source_id, count in rows}


def last_runs(tenant: TenantContext, source_ids: list[uuid.UUID]) -> dict[uuid.UUID, SourceRun]:
    if not source_ids:
        return {}
    runs = tenant.db.scalars(
        select(SourceRun)
        .where(SourceRun.source_id.in_(source_ids))
        .ext(distinct_on(SourceRun.source_id))
        .order_by(SourceRun.source_id, SourceRun.started_at.desc())
    )
    return {run.source_id: run for run in runs}


def list_runs(tenant: TenantContext, source_id: uuid.UUID) -> list[SourceRun]:
    source = _get(tenant, source_id)
    return list(
        tenant.db.scalars(
            select(SourceRun)
            .where(SourceRun.source_id == source.id)
            .order_by(SourceRun.started_at.desc())
            .limit(RUNS_SHOWN)
        )
    )


def _like(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def list_postings(tenant: TenantContext, filters: PostingFilters) -> tuple[list[RawPosting], int]:
    stmt = select(RawPosting)
    if filters.source_id is not None:
        stmt = stmt.where(RawPosting.source_id == filters.source_id)
    if filters.q and filters.q.strip():
        pattern = _like(filters.q.strip())
        stmt = stmt.where(
            or_(
                RawPosting.title.ilike(pattern),
                RawPosting.company.ilike(pattern),
                RawPosting.sender_email.ilike(pattern),
                RawPosting.sender_name.ilike(pattern),
            )
        )
    total = tenant.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = tenant.db.scalars(
        stmt.order_by(RawPosting.fetched_at.desc(), RawPosting.id)
        .limit(filters.limit)
        .offset(filters.offset)
    )
    return list(rows), total


def get_posting(tenant: TenantContext, posting_id: uuid.UUID) -> RawPosting:
    posting = tenant.db.get(RawPosting, posting_id)
    if posting is None:
        raise NotFoundError("Posting not found.")
    return posting


def _kind(annotation: Any) -> str:
    if get_origin(annotation) in (Union, UnionType):
        annotation = next(arg for arg in get_args(annotation) if arg is not type(None))
    if annotation is bool:
        return "boolean"
    if annotation is int:
        return "number"
    if get_origin(annotation) is list:
        return "list"
    return "text"


def _fields(model: type[BaseModel]) -> list[CatalogFieldOut]:
    fields = []
    for name, info in model.model_fields.items():
        minimum = next((m.ge for m in info.metadata if isinstance(m, annotated_types.Ge)), None)
        maximum = next((m.le for m in info.metadata if isinstance(m, annotated_types.Le)), None)
        default = None if info.default is PydanticUndefined else info.default
        fields.append(
            CatalogFieldOut(
                name=name,
                label=info.title or name.replace("_", " ").capitalize(),
                kind=_kind(info.annotation),  # type: ignore[arg-type]
                required=info.is_required(),
                default=default,
                help=info.description,
                minimum=minimum,
                maximum=maximum,
            )
        )
    return fields


def catalog() -> list[CatalogAdapterOut]:
    """Every adapter and provider pair, with the settings form each one needs."""
    return [
        CatalogAdapterOut(
            adapter=kind,
            provider=provider,
            label=cls.LABEL,
            secret_label=cls.SECRET_LABEL,
            fields=_fields(cls.CONFIG),
        )
        for (kind, provider), cls in adapters.REGISTRY.items()
    ]
