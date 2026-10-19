"""Resume uploads, retries and the parse pipeline. No HTTP here.

Parsing runs in a Celery task in three steps, so no database transaction stays open during
the slow LLM call:
1. read the queued resume;
2. download the file, extract its text and call the LLM (no transaction);
3. under the agency's candidate lock: find a duplicate, then create or merge the candidate,
   store the parse and log it, in one transaction.
"""

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

from app.ai.llm import LLMError, LLMNotConfiguredError, LLMUnavailableError
from app.core.db import run_after_commit
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates import dedup, embedding, extract, parsing
from app.modules.candidates.models import (
    Candidate,
    CandidateImport,
    CandidateResume,
    CandidateSource,
    ImportKind,
    ImportStatus,
    MatchReason,
    ResumeStatus,
)
from app.modules.integrations.file_storage import (
    StorageError,
    StoredFileNotFound,
    get_file_storage,
)
from app.modules.integrations.virus_scan import (
    ScanError,
    ScannerNotConfiguredError,
    ThreatFoundError,
    get_scanner,
)

logger = logging.getLogger(__name__)

MAX_FILES_PER_REQUEST = 25
# A queued resume whose task was lost (e.g. the broker restarted) can be retried after this.
STUCK_AFTER = timedelta(minutes=15)


@dataclass(frozen=True, slots=True)
class UploadedFile:
    filename: str | None
    data: bytes


@dataclass(frozen=True, slots=True)
class RejectedFile:
    filename: str
    reason: str


@dataclass(frozen=True, slots=True)
class UploadResult:
    candidate_import: CandidateImport | None
    resumes: list[CandidateResume]
    rejected: list[RejectedFile]


class TransientParseError(Exception):
    """A temporary failure (AI or storage unavailable). The task retries, then gives up."""

    def __init__(self, user_message: str) -> None:
        super().__init__(user_message)
        self.user_message = user_message


def _now() -> datetime:
    return datetime.now(UTC)


def resume_key(agency_id: uuid.UUID, resume_id: uuid.UUID) -> str:
    return f"agencies/{agency_id}/resumes/{resume_id}"


def can_retry(resume: CandidateResume, now: datetime | None = None) -> bool:
    if resume.status is ResumeStatus.FAILED:
        return True
    return (
        resume.status is ResumeStatus.QUEUED and resume.updated_at < (now or _now()) - STUCK_AFTER
    )


def _enqueue_parse(db: Session, agency_id: uuid.UUID, resume_id: uuid.UUID) -> None:
    from app.modules.candidates.tasks import parse_resume

    args = (str(agency_id), str(resume_id))
    run_after_commit(db, lambda: parse_resume.delay(*args))


def _store_resume(
    tenant: TenantContext,
    upload: UploadedFile,
    *,
    candidate_import: CandidateImport | None = None,
    candidate: Candidate | None = None,
) -> CandidateResume:
    """Check, store and record one file (not committed). Raises UnsupportedFileError."""
    checked = extract.check_resume_file(upload.filename, upload.data)
    try:
        get_scanner().scan(upload.data)
    except ScannerNotConfiguredError:
        raise extract.UnsupportedFileError(
            "Resume uploads are off: this server has no virus scanner set up (CLAMAV_HOST)."
        ) from None
    except ThreatFoundError:
        raise extract.UnsupportedFileError(
            "This file failed a security scan and was not stored."
        ) from None
    except ScanError:
        raise extract.UnsupportedFileError(
            "The file couldn't be checked right now. Please try again."
        ) from None
    resume_id = uuid.uuid4()
    resume = CandidateResume(
        id=resume_id,
        filename=checked.filename,
        content_type=checked.content_type,
        file_size=len(upload.data),
        file_key=resume_key(tenant.agency_id, resume_id),
        file_sha256=hashlib.sha256(upload.data).hexdigest(),
        status=ResumeStatus.QUEUED,
        uploaded_by_user_id=tenant.user_id,
        candidate_import=candidate_import,
        candidate=candidate,
    )
    try:
        get_file_storage().put(resume.file_key, upload.data, checked.content_type)
    except StorageError:
        raise extract.UnsupportedFileError(
            "The file couldn't be stored. Please try again."
        ) from None
    tenant.db.add(resume)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="resume.uploaded",
        entity_type="resume",
        entity_id=resume.id,
        metadata={
            "filename": resume.filename,
            "import_id": candidate_import.id if candidate_import else None,
            "candidate_id": candidate.id if candidate else None,
        },
    )

    # The same file already parsed: no need to spend an LLM call on it again.
    scope = CandidateResume.candidate_id == candidate.id if candidate else true()
    existing = tenant.db.scalar(
        select(CandidateResume)
        .where(
            CandidateResume.file_sha256 == resume.file_sha256,
            CandidateResume.status == ResumeStatus.PARSED,
            CandidateResume.id != resume.id,
            scope,
        )
        .order_by(CandidateResume.created_at)
        .limit(1)
    )
    if existing is not None:
        _mark_duplicate(tenant.db, resume, existing.candidate_id, Actor.system())
    else:
        _enqueue_parse(tenant.db, tenant.agency_id, resume.id)
    return resume


def _mark_duplicate(
    db: Session, resume: CandidateResume, candidate_id: uuid.UUID | None, actor: Actor
) -> None:
    resume.status = ResumeStatus.DUPLICATE
    resume.candidate_id = candidate_id
    resume.error_message = None
    log_activity(
        db,
        actor=actor,
        action="resume.duplicate",
        entity_type="resume",
        entity_id=resume.id,
        metadata={"filename": resume.filename, "candidate_id": candidate_id},
    )


def upload_resumes(
    tenant: TenantContext, files: list[UploadedFile], import_id: uuid.UUID | None = None
) -> UploadResult:
    """Store and queue a batch of resumes. Bad files are rejected one by one, not the batch."""
    if not files:
        raise DomainError("Choose at least one file.")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise DomainError(f"Upload at most {MAX_FILES_PER_REQUEST} files at a time.")
    db = tenant.db
    candidate_import: CandidateImport | None = None
    if import_id is not None:
        candidate_import = db.get(CandidateImport, import_id)
        if candidate_import is None or candidate_import.kind is not ImportKind.RESUMES:
            raise NotFoundError("Import not found.")

    rejected: list[RejectedFile] = []
    accepted: list[UploadedFile] = []
    for upload in files:
        try:
            extract.check_resume_file(upload.filename, upload.data)
            accepted.append(upload)
        except extract.UnsupportedFileError as exc:
            rejected.append(RejectedFile(extract.safe_filename(upload.filename), str(exc)))
    if not accepted:
        return UploadResult(candidate_import, [], rejected)

    if candidate_import is None:
        candidate_import = CandidateImport(
            id=uuid.uuid4(),
            kind=ImportKind.RESUMES,
            status=ImportStatus.PROCESSING,
            created_by_user_id=tenant.user_id,
        )
        db.add(candidate_import)
        log_activity(
            db,
            actor=tenant.actor,
            action="import.created",
            entity_type="import",
            entity_id=candidate_import.id,
            metadata={"kind": ImportKind.RESUMES},
        )
    resumes: list[CandidateResume] = []
    for upload in accepted:
        try:
            resumes.append(_store_resume(tenant, upload, candidate_import=candidate_import))
        except extract.UnsupportedFileError as exc:  # storage failure
            rejected.append(RejectedFile(extract.safe_filename(upload.filename), str(exc)))
    if not resumes:
        db.rollback()
        return UploadResult(None, [], rejected)
    candidate_import.total_rows += len(resumes)
    db.commit()
    return UploadResult(candidate_import, resumes, rejected)


def upload_candidate_resume(
    tenant: TenantContext, candidate_id: uuid.UUID, upload: UploadedFile
) -> CandidateResume:
    """A new resume version for a known candidate (no duplicate matching needed)."""
    candidate = tenant.db.get(Candidate, candidate_id)
    if candidate is None:
        raise NotFoundError("Candidate not found.")
    try:
        resume = _store_resume(tenant, upload, candidate=candidate)
    except extract.UnsupportedFileError as exc:
        raise DomainError(str(exc)) from None
    tenant.db.commit()
    return resume


def get_resume(tenant: TenantContext, resume_id: uuid.UUID) -> CandidateResume:
    resume = tenant.db.get(CandidateResume, resume_id)
    if resume is None:
        raise NotFoundError("Resume not found.")
    return resume


def read_resume_file(tenant: TenantContext, resume_id: uuid.UUID) -> tuple[CandidateResume, bytes]:
    resume = get_resume(tenant, resume_id)
    try:
        return resume, get_file_storage().get(resume.file_key)
    except StoredFileNotFound:
        raise NotFoundError("The resume file is missing.") from None


def list_resumes(
    tenant: TenantContext,
    *,
    import_id: uuid.UUID | None = None,
    candidate_id: uuid.UUID | None = None,
    status: ResumeStatus | None = None,
    limit: int = 100,
) -> list[CandidateResume]:
    stmt = select(CandidateResume).order_by(CandidateResume.created_at.desc(), CandidateResume.id)
    if import_id is not None:
        stmt = stmt.where(CandidateResume.import_id == import_id)
    if candidate_id is not None:
        stmt = stmt.where(CandidateResume.candidate_id == candidate_id)
    if status is not None:
        stmt = stmt.where(CandidateResume.status == status)
    return list(tenant.db.scalars(stmt.limit(limit)))


def retry_resume(tenant: TenantContext, resume_id: uuid.UUID) -> CandidateResume:
    db = tenant.db
    resume = db.scalar(
        select(CandidateResume).where(CandidateResume.id == resume_id).with_for_update()
    )
    if resume is None:
        raise NotFoundError("Resume not found.")
    if not can_retry(resume):
        raise ConflictError("Only a failed parse can be retried.")
    resume.status = ResumeStatus.QUEUED
    resume.error_message = None
    log_activity(
        db,
        actor=tenant.actor,
        action="resume.retry_requested",
        entity_type="resume",
        entity_id=resume.id,
        metadata={"filename": resume.filename},
    )
    _enqueue_parse(db, tenant.agency_id, resume.id)
    db.commit()
    return resume


# --- The parse pipeline (runs in the worker) ------------------------------------------------


def mark_failed(agency_id: uuid.UUID, resume_id: uuid.UUID, message: str) -> None:
    with tenant_session(agency_id) as db:
        resume = db.scalar(
            select(CandidateResume).where(CandidateResume.id == resume_id).with_for_update()
        )
        if resume is None or resume.status is not ResumeStatus.QUEUED:
            return
        resume.status = ResumeStatus.FAILED
        resume.error_message = message[:500]
        resume.attempts += 1
        log_activity(
            db,
            actor=Actor.system(),
            action="resume.parse_failed",
            entity_type="resume",
            entity_id=resume.id,
            metadata={"filename": resume.filename, "error": resume.error_message},
        )
        db.commit()


def process_resume(agency_id: uuid.UUID, resume_id: uuid.UUID) -> None:
    """Parse one queued resume. Raises TransientParseError for failures worth retrying."""
    with tenant_session(agency_id) as db:
        resume = db.get(CandidateResume, resume_id)
        if resume is None or resume.status is not ResumeStatus.QUEUED:
            logger.info("resume %s is no longer queued; skipping", resume_id)
            return
        file_key, content_type = resume.file_key, resume.content_type

    kind: extract.FileKind = "pdf" if content_type == extract.CONTENT_TYPES["pdf"] else "docx"
    try:
        text = extract.extract_text(get_file_storage().get(file_key), kind)
        result = parsing.call_llm(text)
    except StorageError:
        raise TransientParseError("The file couldn't be read from storage. Try again.") from None
    except LLMUnavailableError:
        raise TransientParseError("The AI service is busy. Try again in a few minutes.") from None
    except StoredFileNotFound:
        mark_failed(agency_id, resume_id, "The uploaded file is missing. Upload it again.")
        return
    except (extract.ExtractionError, parsing.ResumeParseError) as exc:
        mark_failed(agency_id, resume_id, str(exc))
        return
    except LLMNotConfiguredError:
        mark_failed(
            agency_id,
            resume_id,
            "AI parsing isn't set up. Ask your administrator to set up AI parsing.",
        )
        return
    except LLMError as exc:
        logger.warning("resume %s: parse failed: %s", resume_id, type(exc).__name__)
        mark_failed(agency_id, resume_id, "The AI couldn't parse this resume. Try again.")
        return

    _save_parse(agency_id, resume_id, text, result)


def _save_parse(
    agency_id: uuid.UUID, resume_id: uuid.UUID, text: str, result: parsing.ParseResult
) -> None:
    now = _now()
    fields = parsing.candidate_fields(result.resume, now.date())
    with tenant_session(agency_id) as db:
        dedup.lock_candidates(db, agency_id)
        resume = db.scalar(
            select(CandidateResume).where(CandidateResume.id == resume_id).with_for_update()
        )
        if resume is None or resume.status is not ResumeStatus.QUEUED:
            return  # another run got here first
        resume.raw_text = text
        resume.parsed_json = result.resume.model_dump(mode="json") | {"_dropped": result.dropped}
        resume.prompt_id = result.prompt_id
        resume.model = result.model
        resume.parsed_at = now
        resume.attempts += 1
        resume.error_message = None

        candidate: Candidate | None = None
        reason: MatchReason | None = None
        if resume.candidate_id is not None:
            candidate = db.get(Candidate, resume.candidate_id)
            reason = MatchReason.UPLOADED_TO_CANDIDATE
        if candidate is None:
            identity = dedup.Identity(
                full_name=fields["full_name"],
                emails=fields["emails"],
                phones=fields["phones"],
                linkedin_url=fields["linkedin_url"],
                city=fields["city"],
                state=fields["state"],
                employers=parsing.employer_keys(resume.parsed_json),
            )
            found = dedup.find_duplicate(db, identity)
            candidate, reason = found if found else (None, None)

        if candidate is not None and _has_same_file(db, candidate.id, resume):
            _mark_duplicate(db, resume, candidate.id, Actor.ai())
            db.commit()
            return

        log_meta = {
            "resume_id": resume.id,
            "filename": resume.filename,
            "import_id": resume.import_id,
        }
        if candidate is None:
            candidate = Candidate(id=uuid.uuid4(), source=CandidateSource.RESUME_UPLOAD)
            dedup.apply_new(candidate, fields)
            db.add(candidate)
            log_activity(
                db,
                actor=Actor.ai(),
                action="candidate.created",
                entity_type="candidate",
                entity_id=candidate.id,
                metadata=log_meta | {"via": "resume"},
            )
        else:
            changed = dedup.merge(candidate, fields, overwrite=True)
            log_activity(
                db,
                actor=Actor.ai(),
                action="candidate.merged",
                entity_type="candidate",
                entity_id=candidate.id,
                metadata=log_meta | {"via": "resume", "matched_on": reason, "fields": changed},
            )

        latest = db.scalar(
            select(func.max(CandidateResume.version)).where(
                CandidateResume.candidate_id == candidate.id
            )
        )
        resume.candidate = candidate
        resume.version = (latest or 0) + 1
        resume.match_reason = reason
        resume.status = ResumeStatus.PARSED
        log_activity(
            db,
            actor=Actor.ai(),
            action="resume.parsed",
            entity_type="resume",
            entity_id=resume.id,
            metadata={
                "filename": resume.filename,
                "candidate_id": candidate.id,
                "version": resume.version,
                "prompt": result.prompt_id,
                "dropped": result.dropped,
            },
        )
        embedding.enqueue_embedding(db, agency_id, [candidate.id])
        db.commit()


def _has_same_file(db: Session, candidate_id: uuid.UUID, resume: CandidateResume) -> bool:
    return (
        db.scalar(
            select(CandidateResume.id)
            .where(
                CandidateResume.candidate_id == candidate_id,
                CandidateResume.file_sha256 == resume.file_sha256,
                CandidateResume.status == ResumeStatus.PARSED,
                CandidateResume.id != resume.id,
            )
            .limit(1)
        )
        is not None
    )
