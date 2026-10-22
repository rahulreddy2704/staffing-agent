"""ATS pulls with validated, tenant-scoped, idempotent record updates."""

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.ats.adapters import ATSConfigError, build_adapter
from app.modules.ats.models import AtsConnection, ATSExternalEntityType, AtsExternalLink, AtsRun
from app.modules.candidates import dedup, embedding
from app.modules.candidates.models import Candidate, CandidateSource
from app.modules.candidates.schemas import CandidateUpdateIn
from app.modules.jobs.models import JobOrder, JobSource
from app.modules.jobs.schemas import JobCreateIn
from app.modules.jobs.service import _check_rates, _check_refs, _clean


def _hash_fields(fields: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(fields, sort_keys=True, default=str).encode()).hexdigest()


def _candidate(db: Session, local_id: uuid.UUID | None, fields: dict[str, Any]) -> Candidate:
    allowed = set(dedup.SCALAR_FIELDS + dedup.LIST_FIELDS) | {
        "rate_expectation",
        "rate_unit",
        "status",
        "email_opt_out",
        "sms_opt_in",
    }
    if set(fields) - allowed:
        raise ValueError("Unsupported candidate fields")
    values = CandidateUpdateIn.model_validate(fields).normalized_changes()
    if not values.get("full_name"):
        raise ValueError("Candidate needs a name")
    candidate = (
        db.scalar(select(Candidate).where(Candidate.id == local_id).with_for_update())
        if local_id
        else None
    )
    if candidate is None:
        duplicate = dedup.find_duplicate(
            db,
            dedup.Identity(
                full_name=values["full_name"],
                emails=values.get("emails") or [],
                phones=values.get("phones") or [],
                linkedin_url=values.get("linkedin_url"),
                city=values.get("city"),
                state=values.get("state"),
            ),
        )
        if duplicate:
            candidate = db.scalar(
                select(Candidate).where(Candidate.id == duplicate[0].id).with_for_update()
            )
    profile = {
        key: value
        for key, value in values.items()
        if key not in {"sms_opt_in", "email_opt_out", "status"}
    }
    if candidate is None:
        # shortcut: existing import source enum, add an ATS value with a future migration.
        candidate = Candidate(id=uuid.uuid4(), source=CandidateSource.CSV_IMPORT)
        dedup.apply_new(candidate, profile)
        db.add(candidate)
    else:
        dedup.merge(candidate, profile, overwrite=True)
    dedup.merge_safety_fields(candidate, values)
    return candidate


def _job(db: Session, local_id: uuid.UUID | None, fields: dict[str, Any]) -> JobOrder:
    data = JobCreateIn.model_validate(fields)
    values = {name: _clean(name, getattr(data, name)) for name in data.model_fields_set}
    _check_refs(db, values.get("client_id"), values.get("owner_user_id"))
    job = (
        db.scalar(select(JobOrder).where(JobOrder.id == local_id).with_for_update())
        if local_id
        else None
    )
    if job is None:
        # shortcut: existing job source enum, add an ATS value with a future migration.
        job = JobOrder(id=uuid.uuid4(), source=JobSource.MANUAL)
        db.add(job)
    locked = set(job.edited_fields or [])
    rate_fields = {"bill_rate", "pay_rate_min", "pay_rate_max", "rate_unit"}
    if locked & rate_fields:
        locked |= rate_fields
    for name, value in values.items():
        if name not in locked:
            if name == "openings" and value is None:
                value = 1
            if name in {"must_have_skills", "nice_to_have_skills", "work_auth_allowed"}:
                value = value or []
            if name in {"priority", "received_at"} and value is None:
                continue
            setattr(job, name, value)
    _check_rates(job)
    return job


def _sync(
    db: Session,
    agency_id: uuid.UUID,
    connection: AtsConnection,
    run: AtsRun,
    entity_type: ATSExternalEntityType,
) -> tuple[int, dict[str, list[str]]]:
    stream = "candidates" if entity_type == ATSExternalEntityType.CANDIDATE else "jobs"
    errors: dict[str, list[str]] = {}
    upserted = 0
    try:
        adapter = build_adapter(connection.provider, connection.config, connection.secret_encrypted)
        pull = adapter.pull_candidates if stream == "candidates" else adapter.pull_jobs
        result = pull(connection.last_run_at, (connection.cursor or {}).get(stream, {}))
    except (ATSConfigError, NotImplementedError, ValueError, ConnectionError, TimeoutError) as exc:
        run.error_count += 1
        return 0, {"pull": [f"Provider pull failed ({type(exc).__name__})"]}
    if result.error:
        run.error_count += 1
        return 0, {"pull": ["Provider reported a pull failure"]}
    if stream == "candidates":
        dedup.lock_candidates(db, agency_id)
    for index, record in enumerate(getattr(result, stream), start=1):
        try:
            with db.begin_nested():
                if not record.external_id or len(record.external_id) > 500:
                    raise ValueError("Invalid external ID")
                link = db.scalar(
                    select(AtsExternalLink).where(
                        AtsExternalLink.connection_id == connection.id,
                        AtsExternalLink.entity_type == entity_type,
                        AtsExternalLink.external_id == record.external_id,
                    )
                )
                model = Candidate if stream == "candidates" else JobOrder
                fields_hash = _hash_fields(record.fields)
                if link and link.last_external_hash == fields_hash and db.get(model, link.local_id):
                    continue
                upsert = _candidate if stream == "candidates" else _job
                entity = upsert(db, link.local_id if link else None, record.fields)
                if link is None:
                    link = AtsExternalLink(
                        agency_id=agency_id,
                        connection_id=connection.id,
                        provider=connection.provider,
                        entity_type=entity_type,
                        external_id=record.external_id,
                    )
                    db.add(link)
                link.local_id = entity.id
                link.last_external_hash = fields_hash
                link.synced_at = datetime.now(UTC)
                log_activity(
                    db,
                    actor=Actor.system(),
                    action=f"{entity_type.value}.ats_synced",
                    entity_type=entity_type.value,
                    entity_id=entity.id,
                    metadata={"provider": connection.provider, "connection_id": connection.id},
                )
                db.flush()
            if stream == "candidates":
                embedding.enqueue_embedding(db, agency_id, [entity.id])
            upserted += 1
        except (ValueError, DomainError, IntegrityError, DataError) as exc:
            # Provider data and SQL exceptions may contain personal data or credentials.
            errors.setdefault(stream, []).append(f"Record {index} rejected ({type(exc).__name__})")
            run.error_count += 1
    if not errors:
        connection.cursor = {**(connection.cursor or {}), stream: result.next_cursor}
    return upserted, errors


def sync_candidates(
    db: Session, agency_id: uuid.UUID, connection: AtsConnection, run: AtsRun
) -> tuple[int, dict[str, list[str]]]:
    return _sync(db, agency_id, connection, run, ATSExternalEntityType.CANDIDATE)


def sync_jobs(
    db: Session, agency_id: uuid.UUID, connection: AtsConnection, run: AtsRun
) -> tuple[int, dict[str, list[str]]]:
    return _sync(db, agency_id, connection, run, ATSExternalEntityType.JOB)


def push_submittal(
    db: Session, agency_id: uuid.UUID, connection: AtsConnection, submittal_id: uuid.UUID
) -> bool:
    """Outbound delivery is unavailable until a provider mapping is implemented."""
    return False
