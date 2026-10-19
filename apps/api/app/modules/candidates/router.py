import uuid
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.core.errors import DomainError
from app.core.tenancy import Tenant, TenantAdmin
from app.events.schemas import ActivityListOut, ActivityOut
from app.modules.auth.schemas import InviterOut
from app.modules.candidates import csv_mapping, erasure, extract, imports, resumes, service
from app.modules.candidates.models import (
    CandidateImport,
    CandidateResume,
    CandidateStatus,
    ImportKind,
    ResumeStatus,
    WorkAuthorization,
)
from app.modules.candidates.schemas import (
    CandidateDetailOut,
    CandidateListItem,
    CandidateListOut,
    CandidateOut,
    CandidateUpdateIn,
    CsvFieldOut,
    CsvStartIn,
    ImportDetailOut,
    ImportListOut,
    ImportOut,
    ProfileOut,
    RejectedFileOut,
    ResumeDetailOut,
    ResumeListOut,
    ResumeOut,
    ResumeScannerOut,
    UploadResultOut,
)
from app.modules.integrations.virus_scan import scanner_configured

router = APIRouter()

# Body size limits for these routes are set in app/main.py (BodySizeLimitMiddleware).
MAX_RESUME_REQUEST_BYTES = 60 * 1024 * 1024
MAX_SINGLE_RESUME_REQUEST_BYTES = extract.MAX_RESUME_BYTES + 1024 * 1024
MAX_CSV_REQUEST_BYTES = imports.MAX_CSV_BYTES + 1024 * 1024


def _read(upload: UploadFile, limit: int) -> resumes.UploadedFile:
    data = upload.file.read(limit + 1)
    if len(data) > limit:
        raise DomainError(f"{upload.filename or 'The file'} is too large.")
    return resumes.UploadedFile(filename=upload.filename, data=data)


def _resume_out(resume: CandidateResume) -> ResumeOut:
    return ResumeOut.model_validate(resume).model_copy(
        update={"can_retry": resumes.can_retry(resume)}
    )


def _import_out(item: CandidateImport, progress: imports.ImportProgress) -> ImportOut:
    creator = item.created_by
    return ImportOut(
        id=item.id,
        kind=item.kind,
        status=progress.status,
        filename=item.filename,
        total=progress.total,
        created=progress.created,
        merged=progress.merged,
        skipped=progress.skipped,
        failed=progress.failed,
        queued=progress.queued,
        duplicate=progress.duplicate,
        error_message=item.error_message,
        created_by=InviterOut.model_validate(creator) if creator else None,
        created_at=item.created_at,
        started_at=item.started_at,
        completed_at=item.completed_at,
    )


# --- Candidates ------------------------------------------------------------------------------


@router.get("/candidates", tags=["candidates"])
def list_candidates(
    tenant: Tenant,
    q: Annotated[str | None, Query(max_length=200)] = None,
    skills: Annotated[list[str], Query(max_length=20)] = [],  # noqa: B006 (FastAPI copies it)
    location: Annotated[str | None, Query(max_length=200)] = None,
    work_authorization: Annotated[list[WorkAuthorization], Query()] = [],  # noqa: B006
    status: Annotated[list[CandidateStatus], Query()] = [],  # noqa: B006
    contacted_since: datetime | None = None,
    not_contacted_since: datetime | None = None,
    never_contacted: bool = False,
    bench: bool | None = None,
    sort: Literal["relevance", "updated", "name"] = "relevance",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> CandidateListOut:
    filters = service.CandidateFilters(
        q=q,
        skills=skills,
        location=location,
        work_authorization=work_authorization,
        status=status,
        contacted_since=contacted_since,
        not_contacted_since=not_contacted_since,
        never_contacted=never_contacted,
        bench=bench,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    items, total = service.list_candidates(tenant, filters)
    return CandidateListOut(items=[CandidateListItem.model_validate(c) for c in items], total=total)


@router.get("/candidates/{candidate_id}", tags=["candidates"])
def get_candidate(candidate_id: uuid.UUID, tenant: Tenant) -> CandidateDetailOut:
    detail = service.get_candidate(tenant, candidate_id)
    return CandidateDetailOut(
        **CandidateOut.model_validate(detail.candidate).model_dump(),
        resumes=[_resume_out(r) for r in detail.resumes],
        profile=ProfileOut(**detail.profile) if detail.profile else None,
    )


@router.patch("/candidates/{candidate_id}", tags=["candidates"])
def update_candidate(
    candidate_id: uuid.UUID, data: CandidateUpdateIn, tenant: Tenant
) -> CandidateOut:
    return CandidateOut.model_validate(service.update_candidate(tenant, candidate_id, data))


@router.delete(
    "/candidates/{candidate_id}", status_code=204, response_class=Response, tags=["candidates"]
)
def delete_candidate(candidate_id: uuid.UUID, tenant: TenantAdmin) -> Response:
    erasure.delete_candidate(tenant, candidate_id)
    return Response(status_code=204)


@router.post("/candidates/{candidate_id}/anonymise", tags=["candidates"])
def anonymise_candidate(candidate_id: uuid.UUID, tenant: TenantAdmin) -> CandidateOut:
    erasure.anonymise(tenant, candidate_id)
    return CandidateOut.model_validate(service.get_candidate(tenant, candidate_id).candidate)


@router.get("/candidates/{candidate_id}/export", tags=["candidates"])
def export_candidate(candidate_id: uuid.UUID, tenant: TenantAdmin) -> JSONResponse:
    return JSONResponse(
        jsonable_encoder(erasure.export(tenant, candidate_id)),
        headers={"Content-Disposition": f'attachment; filename="candidate-{candidate_id}.json"'},
    )


@router.get("/candidates/{candidate_id}/activity", tags=["candidates"])
def candidate_activity(
    candidate_id: uuid.UUID,
    tenant: Tenant,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    before_id: uuid.UUID | None = None,
) -> ActivityListOut:
    rows = service.candidate_activity(tenant, candidate_id, limit=limit, before_id=before_id)
    return ActivityListOut(items=[ActivityOut.from_row(activity, name) for activity, name in rows])


@router.post("/candidates/{candidate_id}/resumes", status_code=201, tags=["candidates"])
def upload_candidate_resume(
    candidate_id: uuid.UUID, tenant: Tenant, file: Annotated[UploadFile, File()]
) -> ResumeOut:
    upload = _read(file, extract.MAX_RESUME_BYTES)
    return _resume_out(resumes.upload_candidate_resume(tenant, candidate_id, upload))


# --- Imports ---------------------------------------------------------------------------------


@router.post("/candidate-imports/resumes", status_code=201, tags=["imports"])
def upload_resumes(
    tenant: Tenant,
    files: Annotated[list[UploadFile], File()],
    import_id: Annotated[uuid.UUID | None, Form()] = None,
) -> UploadResultOut:
    uploads = [_read(f, extract.MAX_RESUME_BYTES) for f in files]
    result = resumes.upload_resumes(tenant, uploads, import_id)
    candidate_import = None
    if result.candidate_import is not None:
        item = imports.get_import(tenant, result.candidate_import.id)
        candidate_import = _import_out(item, imports.progress(tenant.db, [item])[item.id])
    return UploadResultOut(
        candidate_import=candidate_import,
        resumes=[_resume_out(r) for r in result.resumes],
        rejected=[RejectedFileOut(filename=r.filename, reason=r.reason) for r in result.rejected],
    )


@router.post("/candidate-imports/csv", status_code=201, tags=["imports"])
def upload_csv(tenant: Tenant, file: Annotated[UploadFile, File()]) -> ImportDetailOut:
    upload = _read(file, imports.MAX_CSV_BYTES)
    candidate_import = imports.preview_csv(tenant, upload.filename, upload.data)
    return get_import(candidate_import.id, tenant)


@router.post("/candidate-imports/{import_id}/start", tags=["imports"])
def start_csv_import(import_id: uuid.UUID, data: CsvStartIn, tenant: Tenant) -> ImportDetailOut:
    imports.start_csv_import(
        tenant, import_id, data.mapping, sms_consent_attested=data.sms_consent_attested
    )
    return get_import(import_id, tenant)


@router.get("/candidate-imports", tags=["imports"])
def list_imports(tenant: Tenant, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> ImportListOut:
    items = imports.list_imports(tenant, limit)
    progress = imports.progress(tenant.db, items)
    return ImportListOut(items=[_import_out(item, progress[item.id]) for item in items])


@router.get("/candidate-imports/{import_id}", tags=["imports"])
def get_import(import_id: uuid.UUID, tenant: Tenant) -> ImportDetailOut:
    item = imports.get_import(tenant, import_id)
    progress = imports.progress(tenant.db, [item])[item.id]
    batch = (
        resumes.list_resumes(tenant, import_id=item.id, limit=500)
        if item.kind is ImportKind.RESUMES
        else []
    )
    return ImportDetailOut(
        **_import_out(item, progress).model_dump(),
        resumes=[_resume_out(r) for r in batch],
        row_errors=item.row_errors,
        preview=item.preview,
        column_mapping=item.column_mapping,
        fields=[
            CsvFieldOut(field=name, label=label, multiple=multiple)
            for name, (label, multiple) in csv_mapping.CSV_FIELDS.items()
        ],
    )


# --- Resumes ---------------------------------------------------------------------------------


@router.get("/resumes", tags=["resumes"])
def list_resumes(
    tenant: Tenant,
    status: ResumeStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ResumeListOut:
    items = resumes.list_resumes(tenant, status=status, limit=limit)
    return ResumeListOut(items=[_resume_out(r) for r in items])


@router.get("/resumes/scanner", tags=["resumes"])
def resume_scanner(tenant: Tenant) -> ResumeScannerOut:
    return ResumeScannerOut(enabled=scanner_configured())


@router.get("/resumes/{resume_id}", tags=["resumes"])
def get_resume(resume_id: uuid.UUID, tenant: Tenant) -> ResumeDetailOut:
    resume = resumes.get_resume(tenant, resume_id)
    parsed = resume.parsed_json
    if parsed is not None:
        parsed = {k: v for k, v in parsed.items() if not k.startswith("_")}
    return ResumeDetailOut(
        **_resume_out(resume).model_dump(), raw_text=resume.raw_text, parsed=parsed
    )


@router.get(
    "/resumes/{resume_id}/file",
    tags=["resumes"],
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}, extract.CONTENT_TYPES["docx"]: {}}}},
)
def download_resume(resume_id: uuid.UUID, tenant: Tenant) -> Response:
    resume, data = resumes.read_resume_file(tenant, resume_id)
    # PDFs open in the browser's viewer; Word files download. The type was checked by content
    # at upload, and nosniff stops the browser from guessing another.
    disposition = "inline" if resume.content_type == extract.CONTENT_TYPES["pdf"] else "attachment"
    ascii_name = resume.filename.encode("ascii", "replace").decode().replace('"', "'")
    utf8_name = quote(resume.filename)
    return Response(
        content=data,
        media_type=resume.content_type,
        headers={
            "Content-Disposition": (
                f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{utf8_name}"
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            # The candidate page shows PDFs in an iframe; nobody else may frame them.
            "X-Frame-Options": "SAMEORIGIN",
            "Content-Security-Policy": "frame-ancestors 'self'",
        },
    )


@router.post("/resumes/{resume_id}/retry", tags=["resumes"])
def retry_resume(resume_id: uuid.UUID, tenant: Tenant) -> ResumeOut:
    return _resume_out(resumes.retry_resume(tenant, resume_id))
