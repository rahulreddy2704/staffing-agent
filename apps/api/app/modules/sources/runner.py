"""Running sources: the scheduler's scan, and one source's fetch, store and record.

- The beat task calls dispatch_due() every few minutes. It finds due sources across agencies
  with lookup_due_sources (ids only) and queues one run_source task each, so a failing or
  slow source never holds up the others.
- One run per source at a time: a Postgres advisory lock held on its own connection while the
  run is in progress. A crashed worker's lock goes with its connection.
- The fetch runs outside any transaction. One transaction then stores the new postings, the
  run row, the source's status and one activity (not one per posting).
- Exact repeats are skipped: the same content hash anywhere in the agency, or the same
  external id from this source. A repeat only updates last_seen_at.
- A failed run doubles the wait before the next one, up to a day. Network errors were already
  retried with backoff inside the integration clients.
- A run that stored new postings queues BS2's requirements.ingest_postings, which turns each
  into a requirement (requirements/ingest.py).
"""

import hashlib
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import ValidationError
from sqlalchemy import and_, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_engine
from app.core.secrets import SecretUnreadableError, decrypt_secret
from app.core.tenancy import cross_tenant_lookup_all, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.integrations.errors import IntegrationError
from app.modules.integrations.file_storage import get_file_storage
from app.modules.integrations.public_fetch import SiteRefused
from app.modules.sources import adapters, keywords
from app.modules.sources.adapters import dice
from app.modules.sources.adapters.base import FetchResult, SourceConfigError
from app.modules.sources.models import (
    AdapterKind,
    Provider,
    RawPosting,
    RunStatus,
    RunTrigger,
    Source,
    SourceRun,
)

logger = logging.getLogger(__name__)

DISPATCH_LIMIT = 500
MAX_BACKOFF = timedelta(hours=24)
LOOKUP_CHUNK = 500


class RunOutcome(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BUSY = "busy"  # another run of this source is in progress
    NOT_DUE = "not_due"  # a scheduled run found the source turned off or already run
    MISSING = "missing"


@dataclass(frozen=True, slots=True)
class _Snapshot:
    adapter: AdapterKind
    provider: Provider
    config: dict[str, Any]
    # What the adapter runs with: `config` plus the bench's searches (keywords.py).
    run_config: dict[str, Any] | None
    problem: str | None
    secret: bytes | None
    cursor: dict[str, Any]
    since: datetime | None
    fallback_source_id: uuid.UUID | None = None


def _now() -> datetime:
    return datetime.now(UTC)


def dispatch_due(now: datetime | None = None) -> int:
    """Queue a run for every enabled source whose next run is due. Returns how many."""
    from app.modules.sources.tasks import run_source

    rows = cross_tenant_lookup_all("lookup_due_sources", now or _now(), DISPATCH_LIMIT)
    for row in rows:
        run_source.delay(str(row.agency_id), str(row.source_id), RunTrigger.SCHEDULE.value)
    return len(rows)


@contextmanager
def source_lock(source_id: uuid.UUID) -> Iterator[bool]:
    """Try to take the source's advisory lock; yields whether it was taken."""
    key = int.from_bytes(source_id.bytes[:8], "big", signed=True)
    with get_engine().connect() as conn:
        taken = bool(conn.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": key}).scalar())
        conn.commit()
        try:
            yield taken
        finally:
            if taken:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                conn.commit()


def backoff(source: Source) -> timedelta:
    """The wait after the latest failure: the schedule, doubled for each failure in a row."""
    doublings = min(max(source.consecutive_failures - 1, 0), 10)
    return min(timedelta(minutes=source.schedule_minutes) * 2**doublings, MAX_BACKOFF)


def run_source(
    agency_id: uuid.UUID,
    source_id: uuid.UUID,
    *,
    trigger: RunTrigger,
    requested_by: uuid.UUID | None = None,
    _fallback: bool = True,
) -> RunOutcome:
    with source_lock(source_id) as taken:
        if not taken:
            return RunOutcome.BUSY
        started = _now()
        with tenant_session(agency_id) as db:
            source = db.get(Source, source_id)
            if source is None:
                return RunOutcome.MISSING
            due = (
                source.enabled and source.next_run_at is not None and source.next_run_at <= started
            )
            if trigger is RunTrigger.SCHEDULE and not due:
                return RunOutcome.NOT_DUE
            try:
                run_config, problem = keywords.effective_config(db, dict(source.config)), None
            except SourceConfigError as exc:
                run_config, problem = None, exc.message
            snapshot = _Snapshot(
                adapter=source.adapter,
                provider=source.provider,
                config=dict(source.config),
                run_config=run_config,
                problem=problem,
                secret=source.secret_encrypted,
                cursor=dict(source.cursor),
                since=source.last_success_at,
                fallback_source_id=_fallback_id(source.config),
            )
        result, error, refused = _fetch(agency_id, source_id, snapshot)
        outcome = _record(
            agency_id, source_id, snapshot, trigger, requested_by, started, result, error
        )
    # A refused free source hands the agency's reads to the paid source it names, once.
    if refused and _fallback and snapshot.fallback_source_id is not None:
        run_source(
            agency_id,
            snapshot.fallback_source_id,
            trigger=RunTrigger.MANUAL,
            requested_by=requested_by,
            _fallback=False,
        )
    return outcome


def _fallback_id(config: dict[str, Any]) -> uuid.UUID | None:
    raw = config.get("fallback_source_id")
    try:
        return uuid.UUID(str(raw)) if raw else None
    except ValueError:
        return None


def _fetch(
    agency_id: uuid.UUID, source_id: uuid.UUID, snapshot: _Snapshot
) -> tuple[FetchResult | None, str | None, bool]:
    if snapshot.problem or snapshot.run_config is None:
        return None, snapshot.problem, False
    try:
        if snapshot.adapter is AdapterKind.DICE:
            dice.check_allowed(agency_id)  # ADR 029; before any secret is decrypted
        secret = decrypt_secret(snapshot.secret) if snapshot.secret else None
        adapter = adapters.build(
            snapshot.adapter, snapshot.provider, snapshot.run_config, secret, snapshot.cursor
        )
        return adapter.fetch(snapshot.since), None, False
    except SiteRefused as exc:
        return None, exc.message, True
    except (IntegrationError, SourceConfigError) as exc:
        return None, exc.message, False
    except SecretUnreadableError as exc:
        return None, str(exc), False
    except ValidationError:
        return (
            None,
            "The source's settings are no longer valid. Open the source and save it again.",
            False,
        )
    except Exception:
        logger.exception("source %s: fetch failed", source_id)
        return (
            None,
            "Something went wrong while fetching. The details are in the worker log.",
            False,
        )


def _record(
    agency_id: uuid.UUID,
    source_id: uuid.UUID,
    snapshot: _Snapshot,
    trigger: RunTrigger,
    requested_by: uuid.UUID | None,
    started: datetime,
    result: FetchResult | None,
    error: str | None,
) -> RunOutcome:
    finished = _now()
    with tenant_session(agency_id) as db:
        source = db.scalar(select(Source).where(Source.id == source_id).with_for_update())
        if source is None:
            return RunOutcome.MISSING  # deleted while it ran
        run = SourceRun(
            id=uuid.uuid4(),
            source_id=source.id,
            trigger=trigger,
            status=RunStatus.SUCCEEDED if result is not None else RunStatus.FAILED,
            requested_by_user_id=requested_by,
            started_at=started,
            finished_at=finished,
            since=snapshot.since,
            fetched_count=len(result.postings) if result else 0,
            skipped_count=result.skipped if result else 0,
            error=error[:1000] if error else None,
            details=result.details if result else {},
        )
        db.add(run)
        db.flush()
        if result is not None:
            run.created_count, run.duplicate_count = _store(
                db, agency_id, source, run, result, finished
            )
            # A cursor belongs to the settings it was read with (e.g. one mailbox's UIDs).
            if source.config == snapshot.config:
                source.cursor = result.cursor
            source.last_status = RunStatus.SUCCEEDED
            source.last_success_at = started
            source.last_error = None
            source.consecutive_failures = 0
            source.next_run_at = finished + timedelta(minutes=source.schedule_minutes)
            if run.created_count:
                # BS2 turns the new postings into requirements, in its own task.
                from app.modules.requirements import ingest

                ingest.queue(db, agency_id)
        else:
            source.last_status = RunStatus.FAILED
            source.last_error = run.error
            source.consecutive_failures += 1
            source.next_run_at = finished + backoff(source)
        source.last_run_at = finished
        log_activity(
            db,
            actor=Actor.user(requested_by) if requested_by else Actor.system(),
            action="source.ran" if result is not None else "source.failed",
            entity_type="source",
            entity_id=source.id,
            metadata={
                "name": source.name,
                "trigger": trigger,
                "run_id": run.id,
                "fetched": run.fetched_count,
                "created": run.created_count,
                "duplicates": run.duplicate_count,
                "error": run.error,
            },
        )
        db.commit()
    if result is None:
        logger.warning("source %s run failed: %s", source_id, error)
        return RunOutcome.FAILED
    return RunOutcome.SUCCEEDED


def _original_key(agency_id: uuid.UUID, source_id: uuid.UUID, message_id: str) -> str:
    digest = hashlib.sha256(message_id.encode()).hexdigest()[:40]
    return f"agencies/{agency_id}/sources/{source_id}/{digest}.eml"


def _store(
    db: Session,
    agency_id: uuid.UUID,
    source: Source,
    run: SourceRun,
    result: FetchResult,
    now: datetime,
) -> tuple[int, int]:
    """Add the postings that aren't repeats. Returns (created, duplicates)."""
    fresh, duplicates, externals = {}, 0, set()
    for posting in result.postings:
        digest = posting.content_hash
        if digest in fresh or posting.external_id in externals:
            duplicates += 1
            continue
        fresh[digest] = posting
        externals.add(posting.external_id)

    seen_ids, known_hashes, known_externals = set(), set(), set()
    items = list(fresh.items())
    for start in range(0, len(items), LOOKUP_CHUNK):
        chunk = items[start : start + LOOKUP_CHUNK]
        rows = db.execute(
            select(
                RawPosting.id, RawPosting.content_hash, RawPosting.source_id, RawPosting.external_id
            ).where(
                or_(
                    RawPosting.content_hash.in_([digest for digest, _ in chunk]),
                    and_(
                        RawPosting.source_id == source.id,
                        RawPosting.external_id.in_([p.external_id for _, p in chunk]),
                    ),
                )
            )
        ).all()
        for row in rows:
            seen_ids.add(row.id)
            known_hashes.add(row.content_hash)
            if row.source_id == source.id:
                known_externals.add(row.external_id)
    if seen_ids:
        db.execute(update(RawPosting).where(RawPosting.id.in_(seen_ids)).values(last_seen_at=now))

    created, stored_originals = 0, set()
    storage = get_file_storage()
    for digest, posting in items:
        if digest in known_hashes or posting.external_id in known_externals:
            duplicates += 1
            continue
        file_key = None
        message_id = posting.source_message_id
        if message_id and message_id in result.originals:
            file_key = _original_key(agency_id, source.id, message_id)
            if message_id not in stored_originals:
                storage.put(file_key, result.originals[message_id], "message/rfc822")
                stored_originals.add(message_id)
        row = RawPosting(
            source_id=source.id,
            run=run,
            external_id=posting.external_id,
            source_message_id=posting.source_message_id,
            url=posting.url,
            title=posting.title,
            company=posting.company,
            location_text=posting.location_text,
            body=posting.body,
            posted_at=posting.posted_at,
            fetched_at=now,
            last_seen_at=now,
            sender_email=(posting.sender_email or "")[:320] or None,
            sender_name=posting.sender_name,
            raw=posting.raw,
            file_key=file_key,
            content_hash=digest,
        )
        try:
            with db.begin_nested():
                db.add(row)
        except IntegrityError:
            duplicates += 1  # another source's run stored the same text a moment ago
            continue
        created += 1
    return created, duplicates
