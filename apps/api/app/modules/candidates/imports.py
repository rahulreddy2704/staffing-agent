"""Candidate imports: CSV files (preview, column mapping, background run) and progress for
resume batches. No HTTP here.

A CSV import runs in two steps. Upload stores the file and returns its headers, sample rows
and a suggested mapping; the recruiter confirms the mapping; a Celery task then imports the
rows in batches. Each row is matched against existing candidates (dedup.py) and fills only
blank fields of a match. Row errors are collected, not fatal.
"""

import codecs
import csv
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.db import run_after_commit
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates import csv_mapping, dedup, embedding, normalize
from app.modules.candidates.models import (
    Candidate,
    CandidateImport,
    CandidateResume,
    CandidateSource,
    ConsentSource,
    ImportKind,
    ImportStatus,
    ResumeStatus,
)
from app.modules.integrations.file_storage import get_file_storage

logger = logging.getLogger(__name__)

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 10_000
MAX_COLUMNS = 200
SAMPLE_ROWS = 5
BATCH_SIZE = 100
MAX_ROW_ERRORS = 200


@dataclass(frozen=True, slots=True)
class ImportProgress:
    status: ImportStatus
    total: int
    created: int
    merged: int
    skipped: int
    failed: int
    queued: int
    duplicate: int


def _now() -> datetime:
    return datetime.now(UTC)


def preview_csv(tenant: TenantContext, filename: str | None, data: bytes) -> CandidateImport:
    if not data.strip():
        raise DomainError("The file is empty.")
    if len(data) > MAX_CSV_BYTES:
        raise DomainError("The CSV file is larger than 5 MB. Split it into smaller files.")
    if data[:4] == b"PK\x03\x04" or b"\x00" in data[:4096]:
        raise DomainError("This looks like an Excel file. Save it as CSV (comma-separated) first.")
    text, encoding = csv_mapping.decode(data)
    delimiter = csv_mapping.sniff_delimiter(text)
    try:
        rows = csv_mapping.read_rows(text, delimiter)
    except csv.Error:
        raise DomainError("This file couldn't be read as CSV.") from None
    if len(rows) < 2:
        raise DomainError("The CSV needs a header row and at least one candidate.")
    if len(rows[0]) > MAX_COLUMNS:
        raise DomainError(f"The CSV has more than {MAX_COLUMNS} columns.")
    if len(rows) - 1 > MAX_CSV_ROWS:
        raise DomainError(
            f"The CSV has more than {MAX_CSV_ROWS:,} rows. Split it into smaller files."
        )

    headers = csv_mapping.unique_headers(rows[0])
    import_id = uuid.uuid4()
    file_key = f"agencies/{tenant.agency_id}/imports/{import_id}.csv"
    get_file_storage().put(file_key, data, "text/csv")
    display_name = (normalize.clean_text(filename, 255) or "import.csv").replace("/", "_")
    candidate_import = CandidateImport(
        id=import_id,
        kind=ImportKind.CSV,
        status=ImportStatus.PENDING_MAPPING,
        filename=display_name,
        file_key=file_key,
        total_rows=len(rows) - 1,
        preview={
            "headers": headers,
            "sample_rows": [
                [(normalize.clean_text(cell, 200) or "") for cell in row[: len(headers)]]
                for row in rows[1 : SAMPLE_ROWS + 1]
            ],
            "suggested_mapping": csv_mapping.suggest_mapping(headers),
            "delimiter": delimiter,
            "encoding": encoding,
        },
        created_by_user_id=tenant.user_id,
    )
    tenant.db.add(candidate_import)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="import.created",
        entity_type="import",
        entity_id=import_id,
        metadata={"kind": ImportKind.CSV, "filename": display_name, "rows": len(rows) - 1},
    )
    tenant.db.commit()
    return candidate_import


def start_csv_import(
    tenant: TenantContext,
    import_id: uuid.UUID,
    mapping: dict[str, str | None],
    *,
    sms_consent_attested: bool = False,
) -> CandidateImport:
    """Queue the import. An SMS opt-in column is used only when the recruiter attests the
    agency holds the written consent (TCPA); otherwise it's dropped and nobody is opted in."""
    db = tenant.db
    candidate_import = db.scalar(
        select(CandidateImport).where(CandidateImport.id == import_id).with_for_update()
    )
    if candidate_import is None or candidate_import.kind is not ImportKind.CSV:
        raise NotFoundError("Import not found.")
    if candidate_import.status is not ImportStatus.PENDING_MAPPING:
        raise ConflictError("This import has already started.")
    clean = csv_mapping.validate_mapping(candidate_import.preview.get("headers", []), mapping)
    consent_mapped = "sms_opt_in" in clean.values()
    if not sms_consent_attested:
        clean = {header: field for header, field in clean.items() if field != "sms_opt_in"}
    candidate_import.column_mapping = clean
    candidate_import.status = ImportStatus.QUEUED
    log_activity(
        db,
        actor=tenant.actor,
        action="import.started",
        entity_type="import",
        entity_id=candidate_import.id,
        metadata={
            "kind": ImportKind.CSV,
            "fields": sorted(set(candidate_import.column_mapping.values())),
            **({"sms_consent_attested": sms_consent_attested} if consent_mapped else {}),
        },
    )
    from app.modules.candidates.tasks import run_csv_import

    args = (str(tenant.agency_id), str(candidate_import.id))
    run_after_commit(db, lambda: run_csv_import.delay(*args))
    db.commit()
    return candidate_import


# --- Running a CSV import (in the worker) ---------------------------------------------------


def import_row(
    db: Session,
    fields: dict[str, Any],
    *,
    import_id: uuid.UUID,
    row_number: int,
    imported_by: uuid.UUID | None = None,
) -> tuple[str, Candidate | None]:
    """Create or merge one row. Returns ("created" | "merged" | "skipped", candidate)."""
    identity = dedup.Identity(
        full_name=fields["full_name"],
        emails=fields["emails"],
        phones=fields["phones"],
        linkedin_url=fields["linkedin_url"],
        city=fields["city"],
        state=fields["state"],
    )
    meta = {"via": "csv", "import_id": import_id, "row": row_number}
    found = dedup.find_duplicate(db, identity)
    if found is None:
        candidate = Candidate(id=uuid.uuid4(), source=CandidateSource.CSV_IMPORT)
        new_fields = {k: v for k, v in fields.items() if k not in ("email_opt_out", "sms_opt_in")}
        dedup.apply_new(candidate, new_fields)
        # SMS consent comes only from the agency's own records (attested when the import
        # started), and only for new candidates.
        if fields["sms_opt_in"] is True:
            candidate.record_sms_consent(ConsentSource.CSV_IMPORT, imported_by)
        candidate.email_opt_out = fields["email_opt_out"] is True
        db.add(candidate)
        log_activity(
            db,
            actor=Actor.system(),
            action="candidate.created",
            entity_type="candidate",
            entity_id=candidate.id,
            metadata=meta,
        )
        return "created", candidate
    candidate, reason = found
    changed = dedup.merge(candidate, fields, overwrite=False)
    changed += dedup.merge_safety_fields(candidate, fields)
    if not changed:
        return "skipped", candidate
    log_activity(
        db,
        actor=Actor.system(),
        action="candidate.merged",
        entity_type="candidate",
        entity_id=candidate.id,
        metadata=meta | {"matched_on": reason, "fields": changed},
    )
    return "merged", candidate


def run_csv_import(agency_id: uuid.UUID, import_id: uuid.UUID) -> None:
    with tenant_session(agency_id) as db:
        candidate_import = db.get(CandidateImport, import_id)
        # PROCESSING too: a redelivered task (worker lost mid-import) runs again. Rows already
        # imported match themselves and are skipped.
        if candidate_import is None or candidate_import.status not in (
            ImportStatus.QUEUED,
            ImportStatus.PROCESSING,
        ):
            logger.info("import %s is not queued; skipping", import_id)
            return
        file_key = candidate_import.file_key or ""
        mapping: dict[str, str] = dict(candidate_import.column_mapping)
        preview = dict(candidate_import.preview)
        imported_by = candidate_import.created_by_user_id

    try:
        data = get_file_storage().get(file_key)
        text = codecs.decode(data, preview.get("encoding", "utf-8-sig"))
        rows = csv_mapping.read_rows(text, preview.get("delimiter", ","))
    except Exception as exc:
        logger.warning("import %s: couldn't read the file: %s", import_id, type(exc).__name__)
        _finish(agency_id, import_id, failed_message="The file couldn't be read. Upload it again.")
        return

    headers = csv_mapping.unique_headers(rows[0])
    columns = [(index, mapping[h]) for index, h in enumerate(headers) if h in mapping]
    counts = {"created": 0, "merged": 0, "skipped": 0, "failed": 0}
    errors: list[dict[str, Any]] = []
    data_rows = rows[1 : MAX_CSV_ROWS + 1]
    for start in range(0, len(data_rows), BATCH_SIZE):
        batch = data_rows[start : start + BATCH_SIZE]
        _run_batch(agency_id, import_id, batch, start + 2, columns, counts, errors, imported_by)
    _finish(agency_id, import_id, counts=counts, errors=errors)


def _run_batch(
    agency_id: uuid.UUID,
    import_id: uuid.UUID,
    batch: list[list[str]],
    first_row_number: int,
    columns: list[tuple[int, str]],
    counts: dict[str, int],
    errors: list[dict[str, Any]],
    imported_by: uuid.UUID | None,
) -> None:
    touched: set[uuid.UUID] = set()
    wrote = False
    with tenant_session(agency_id) as db:
        dedup.lock_candidates(db, agency_id)
        for offset, row in enumerate(batch):
            row_number = first_row_number + offset
            values: dict[str, list[str]] = {}
            for index, field in columns:
                if index < len(row):
                    values.setdefault(field, []).append(row[index])
            try:
                with db.begin_nested():
                    outcome, candidate = import_row(
                        db,
                        csv_mapping.row_fields(values),
                        import_id=import_id,
                        row_number=row_number,
                        imported_by=imported_by,
                    )
                    db.flush()
            except csv_mapping.RowError as exc:
                outcome, candidate = "failed", None
                errors.append({"row": row_number, "message": str(exc)})
            except IntegrityError:
                outcome, candidate = "failed", None
                errors.append(
                    {"row": row_number, "message": "The row conflicts with existing data."}
                )
            counts[outcome] += 1
            if candidate is not None and outcome != "skipped":
                touched.add(candidate.id)
                wrote = True
        if wrote:
            # Progress is saved with batches that wrote candidates (and so logged activity).
            _save_progress(db, import_id, counts, errors, ImportStatus.PROCESSING)
            embedding.enqueue_embedding(db, agency_id, touched)
            db.commit()
        else:
            db.rollback()


def _save_progress(
    db: Session,
    import_id: uuid.UUID,
    counts: dict[str, int],
    errors: list[dict[str, Any]],
    status: ImportStatus,
) -> CandidateImport | None:
    candidate_import = db.get(CandidateImport, import_id)
    if candidate_import is None:
        return None
    candidate_import.status = status
    candidate_import.started_at = candidate_import.started_at or _now()
    candidate_import.created_count = counts["created"]
    candidate_import.merged_count = counts["merged"]
    candidate_import.skipped_count = counts["skipped"]
    candidate_import.failed_count = counts["failed"]
    candidate_import.row_errors = errors[:MAX_ROW_ERRORS]
    return candidate_import


def _finish(
    agency_id: uuid.UUID,
    import_id: uuid.UUID,
    *,
    counts: dict[str, int] | None = None,
    errors: list[dict[str, Any]] | None = None,
    failed_message: str | None = None,
) -> None:
    counts = counts or {"created": 0, "merged": 0, "skipped": 0, "failed": 0}
    status = ImportStatus.FAILED if failed_message else ImportStatus.COMPLETED
    with tenant_session(agency_id) as db:
        candidate_import = _save_progress(db, import_id, counts, errors or [], status)
        if candidate_import is None:
            return
        candidate_import.completed_at = _now()
        candidate_import.error_message = failed_message
        log_activity(
            db,
            actor=Actor.system(),
            action="import.failed" if failed_message else "import.completed",
            entity_type="import",
            entity_id=import_id,
            metadata=counts | {"kind": ImportKind.CSV},
        )
        db.commit()


# --- Reading imports -------------------------------------------------------------------------


def list_imports(tenant: TenantContext, limit: int = 20) -> list[CandidateImport]:
    stmt = (
        select(CandidateImport)
        .options(selectinload(CandidateImport.created_by))
        .order_by(CandidateImport.created_at.desc(), CandidateImport.id.desc())
        .limit(limit)
    )
    return list(tenant.db.scalars(stmt))


def get_import(tenant: TenantContext, import_id: uuid.UUID) -> CandidateImport:
    candidate_import = tenant.db.scalar(
        select(CandidateImport)
        .options(selectinload(CandidateImport.created_by))
        .where(CandidateImport.id == import_id)
    )
    if candidate_import is None:
        raise NotFoundError("Import not found.")
    return candidate_import


def progress(db: Session, imports: list[CandidateImport]) -> dict[uuid.UUID, ImportProgress]:
    """Counts per import. Resume batches are counted from their resumes."""
    resume_ids = [i.id for i in imports if i.kind is ImportKind.RESUMES]
    tallies: dict[uuid.UUID, dict[str, int]] = {i: {} for i in resume_ids}
    if resume_ids:
        created_new = CandidateResume.match_reason.is_(None)
        rows = db.execute(
            select(CandidateResume.import_id, CandidateResume.status, created_new, func.count())
            .where(CandidateResume.import_id.in_(resume_ids))
            .group_by(CandidateResume.import_id, CandidateResume.status, created_new)
        )
        for import_id, status, created, count in rows:
            tally = tallies[import_id]
            key = (
                status.value
                if status is not ResumeStatus.PARSED
                else ("created" if created else "merged")
            )
            tally[key] = tally.get(key, 0) + count

    result = {}
    for item in imports:
        if item.kind is ImportKind.RESUMES:
            tally = tallies[item.id]
            queued = tally.get("queued", 0)
            result[item.id] = ImportProgress(
                status=ImportStatus.PROCESSING if queued else ImportStatus.COMPLETED,
                total=sum(tally.values()),
                created=tally.get("created", 0),
                merged=tally.get("merged", 0),
                skipped=0,
                failed=tally.get("failed", 0),
                queued=queued,
                duplicate=tally.get("duplicate", 0),
            )
        else:
            result[item.id] = ImportProgress(
                status=item.status,
                total=item.total_rows,
                created=item.created_count,
                merged=item.merged_count,
                skipped=item.skipped_count,
                failed=item.failed_count,
                queued=0,
                duplicate=0,
            )
    return result
