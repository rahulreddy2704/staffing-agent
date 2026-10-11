"""ATS sync logic: pull, dedupe, upsert."""

import hashlib
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.core.tenancy import TenantContext
from app.modules.ats.adapters import build_adapter
from app.modules.ats.models import AtsConnection, AtsExternalLink, AtsRun, ATSExternalEntityType
from app.modules.candidates.models import Candidate


def _hash_fields(fields: dict[str, Any]) -> str:
    """Hash record fields to detect changes."""
    normalized = str(sorted(fields.items()))
    return hashlib.sha256(normalized.encode()).hexdigest()


def sync_candidates(
    db: TenantContext, agency_id: uuid.UUID, connection: AtsConnection, run: AtsRun
) -> tuple[int, dict[str, list[str]]]:
    """Pull candidates from ATS, dedupe, upsert to database.

    Returns: (upserted_count, error_log)
    """
    errors: dict[str, list[str]] = {}
    upserted = 0

    try:
        adapter = build_adapter(connection.provider, connection.config, connection.secret_encrypted)
        result = adapter.pull_candidates(connection.last_success_at, connection.cursor)

        if result.error:
            errors["pull"] = [result.error]
            return 0, errors

        for record in result.candidates:
            try:
                # Look up existing link
                stmt = select(AtsExternalLink).where(
                    AtsExternalLink.agency_id == agency_id,
                    AtsExternalLink.connection_id == connection.id,
                    AtsExternalLink.entity_type == ATSExternalEntityType.CANDIDATE,
                    AtsExternalLink.external_id == record.external_id,
                )
                link = db.scalars(stmt).first()

                fields_hash = _hash_fields(record.fields)

                # Check if unchanged
                if link and link.last_external_hash == fields_hash:
                    continue

                # Upsert logic: ATS is source of truth for field values, but keep edited_fields
                # For now, just track the link; actual upsert of candidate data happens in service
                if not link:
                    link = AtsExternalLink(
                        agency_id=agency_id,
                        connection_id=connection.id,
                        provider=connection.provider,
                        entity_type=ATSExternalEntityType.CANDIDATE,
                        local_id=uuid.uuid4(),  # Will be updated when matched to local candidate
                        external_id=record.external_id,
                        last_external_hash=fields_hash,
                    )
                    db.add(link)
                else:
                    link.last_external_hash = fields_hash
                    link.synced_at = datetime.utcnow()
                    db.add(link)

                db.flush()
                upserted += 1

            except Exception as e:
                error_msg = f"Candidate {record.external_id}: {str(e)}"
                if "candidate" not in errors:
                    errors["candidate"] = []
                errors["candidate"].append(error_msg)
                run.error_count += 1

        run.cursor = result.next_cursor
        connection.cursor = result.next_cursor

    except Exception as e:
        errors["sync"] = [str(e)]
        run.error_count += 1

    return upserted, errors


def sync_jobs(
    db: TenantContext, agency_id: uuid.UUID, connection: AtsConnection, run: AtsRun
) -> tuple[int, dict[str, list[str]]]:
    """Pull jobs from ATS, dedupe, upsert to database.

    Returns: (upserted_count, error_log)
    """
    errors: dict[str, list[str]] = {}
    upserted = 0

    try:
        adapter = build_adapter(connection.provider, connection.config, connection.secret_encrypted)
        result = adapter.pull_jobs(connection.last_success_at, connection.cursor)

        if result.error:
            errors["pull"] = [result.error]
            return 0, errors

        for record in result.jobs:
            try:
                stmt = select(AtsExternalLink).where(
                    AtsExternalLink.agency_id == agency_id,
                    AtsExternalLink.connection_id == connection.id,
                    AtsExternalLink.entity_type == ATSExternalEntityType.JOB,
                    AtsExternalLink.external_id == record.external_id,
                )
                link = db.scalars(stmt).first()

                fields_hash = _hash_fields(record.fields)

                if link and link.last_external_hash == fields_hash:
                    continue

                if not link:
                    link = AtsExternalLink(
                        agency_id=agency_id,
                        connection_id=connection.id,
                        provider=connection.provider,
                        entity_type=ATSExternalEntityType.JOB,
                        local_id=uuid.uuid4(),
                        external_id=record.external_id,
                        last_external_hash=fields_hash,
                    )
                    db.add(link)
                else:
                    link.last_external_hash = fields_hash
                    link.synced_at = datetime.utcnow()
                    db.add(link)

                db.flush()
                upserted += 1

            except Exception as e:
                error_msg = f"Job {record.external_id}: {str(e)}"
                if "job" not in errors:
                    errors["job"] = []
                errors["job"].append(error_msg)
                run.error_count += 1

        run.cursor = result.next_cursor
        connection.cursor = result.next_cursor

    except Exception as e:
        errors["sync"] = [str(e)]
        run.error_count += 1

    return upserted, errors


def push_submittal(
    db: TenantContext, agency_id: uuid.UUID, connection: AtsConnection, submittal_id: uuid.UUID
) -> bool:
    """Push submittal to ATS. Returns True if successful."""
    try:
        # Find external link for submittal
        stmt = select(AtsExternalLink).where(
            AtsExternalLink.agency_id == agency_id,
            AtsExternalLink.connection_id == connection.id,
            AtsExternalLink.entity_type == ATSExternalEntityType.SUBMITTAL,
            AtsExternalLink.local_id == submittal_id,
        )
        link = db.scalars(stmt).first()

        if not link:
            return False

        adapter = build_adapter(connection.provider, connection.config, connection.secret_encrypted)
        success = adapter.push_submittal(link.external_id, {})
        return success

    except Exception:
        return False
