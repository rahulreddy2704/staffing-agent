"""External requirements (BS2): intake, classification, duplicate groups, edits.

A requirement is a job_orders row with kind = external_requirement. It is open from intake
(status active) until it expires, and the C2 parser reads its skills, title, location and
rates. The classifier (classifier.py) and extractor (extract.py) run at intake and again
after the parse, and a recruiter's edits always win (edited_fields). The feed is in
feed.py. No HTTP here.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import get_settings
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates import normalize
from app.modules.jobs import service as jobs
from app.modules.jobs.models import (
    ApplyMethod,
    JobKind,
    JobOrder,
    JobSource,
    JobStatus,
    ParseStatus,
    RemoteType,
)
from app.modules.matching import service as matching
from app.modules.matching.models import RunTrigger
from app.modules.requirements import classifier, dedupe, extract
from app.modules.requirements.schemas import RequirementPasteIn, RequirementUpdateIn
from app.modules.vendors import service as vendors

OPEN_STATUSES = (JobStatus.ACTIVE, JobStatus.ON_HOLD)
# Duplicates are looked for among requirements received this recently.
DEDUPE_WINDOW = timedelta(days=14)
DEDUPE_CANDIDATES = 500
# pg_advisory_xact_lock(class, key): one requirement intake at a time per agency, so vendor
# creation and duplicate grouping never race.
_LOCK_CLASS = 72_002

# What the classifier sets. A recruiter's edit to one locks it against reclassification.
CLASSIFIED_FIELDS = (
    "c2c_allowed", "tax_terms", "work_auth_allowed", "work_auth_blocked", "third_party_ok",
)  # fmt: skip
EXTRACTED_FIELDS = (
    "vendor_contact_email", "vendor_contact_name", "end_client", "apply_method", "posting_url",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class PostingIn:
    """A requirement as a source delivers it: pasted text, a vendor email, a board posting."""

    text: str
    title: str | None = None
    company: str | None = None
    location_text: str | None = None
    posting_url: str | None = None
    posted_at: datetime | None = None
    # Set for vendor emails: whoever sent it is the contact unless the text names another.
    sender_email: str | None = None
    sender_name: str | None = None
    external_id: str | None = None
    easy_apply: bool = False
    # "remote" / "hybrid" when the source flags it (a board's remote checkbox).
    remote: str | None = None


def now() -> datetime:
    return datetime.now(UTC)


def is_open() -> ColumnElement[bool]:
    """SQL: the requirement is live (open status, not past expires_at). BS3 uses it too."""
    return and_(
        JobOrder.status.in_(OPEN_STATUSES),
        or_(JobOrder.expires_at.is_(None), JobOrder.expires_at > func.now()),
    )


def lock(db: Session, agency_id: uuid.UUID) -> None:
    """Hold the agency's requirement-intake lock until the transaction ends (reentrant)."""
    db.execute(select(func.pg_advisory_xact_lock(_LOCK_CLASS, func.hashtext(str(agency_id)))))


def match_bench(db: Session, job: JobOrder) -> None:
    """The requirement's skills are read, or couldn't be (the rules' fields still match): rank
    the bench for it (BS3). The run's results then refresh the hotlists. Called when its parse
    ends, in that transaction, with the job locked."""
    if job.status is not JobStatus.ACTIVE or (
        job.expires_at is not None and job.expires_at <= now()
    ):
        return
    matching.queue_run(
        db, agency_id=job.agency_id, job=job, trigger=RunTrigger.ACTIVATION, actor=Actor.system()
    )


# --- Classification and extraction ----------------------------------------------------------


def apply_classification(job: JobOrder) -> None:
    """Set the terms the posting states. Locked (edited) fields are kept. On work
    authorization, only a restriction the classifier found replaces the parser's value."""
    result = classifier.classify(job.description_raw or "")
    locked = set(job.edited_fields or [])
    values: dict[str, Any] = {
        "tax_terms": result.tax_terms,
        "work_auth_blocked": result.work_auth_blocked,
        "third_party_ok": result.third_party_ok,
    }
    if result.c2c_allowed is not None or job.c2c_allowed is None:
        values["c2c_allowed"] = result.c2c_allowed
    if result.work_auth_allowed:
        values["work_auth_allowed"] = result.work_auth_allowed
    for name, value in values.items():
        if name not in locked:
            setattr(job, name, value)
    if "c2c_allowed" not in locked:
        job.c2c_confidence = (
            Decimal(str(result.c2c_confidence))
            if result.c2c_confidence is not None and job.c2c_allowed == result.c2c_allowed
            else None
        )
    job.classification = result.as_json()


def _apply_details(db: Session, job: JobOrder, posting: PostingIn, actor: Actor) -> None:
    found = extract.details(
        posting.text,
        sender_email=posting.sender_email,
        sender_name=posting.sender_name,
        company=posting.company,
        given_url=posting.posting_url,
        easy_apply=posting.easy_apply,
    )
    job.vendor_contact_email = found.contact_email
    job.vendor_contact_name = found.contact_name
    job.end_client = found.end_client
    job.apply_method = ApplyMethod(found.apply_method)
    job.posting_url = found.posting_url
    job.vendor = vendors.find_or_create(
        db,
        actor=actor,
        company=found.vendor_company,
        domain=found.vendor_domain,
        contact_name=found.contact_name,
        contact_email=found.contact_email,
    )


# --- Duplicate groups -----------------------------------------------------------------------


def _fingerprint(job: JobOrder) -> dedupe.RoleFingerprint:
    return dedupe.fingerprint(
        title=job.title,
        city=job.city,
        state=job.state,
        end_client=job.end_client,
        text=job.description_raw,
    )


def find_group(db: Session, job: JobOrder) -> uuid.UUID | None:
    """The group of the most similar recent requirement, or None."""
    stmt = (
        select(JobOrder)
        .where(
            JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT,
            JobOrder.id != job.id,
            JobOrder.received_at >= now() - DEDUPE_WINDOW,
            is_open(),
        )
        .order_by(JobOrder.received_at.desc())
        .limit(DEDUPE_CANDIDATES)
    )
    if job.state:
        stmt = stmt.where(or_(JobOrder.state == job.state, JobOrder.state.is_(None)))
    mine = _fingerprint(job)
    best: tuple[float, uuid.UUID] | None = None
    for other in db.scalars(stmt):
        score = dedupe.similarity(mine, _fingerprint(other))
        if score > 0 and (best is None or score > best[0]):
            best = (score, other.dedupe_group_id or other.id)
    return best[1] if best else None


def _has_followers(db: Session, job: JobOrder) -> bool:
    """Other requirements use this one's id as their group id."""
    return (
        db.scalar(
            select(func.count()).where(JobOrder.dedupe_group_id == job.id, JobOrder.id != job.id)
        )
        or 0
    ) > 0


# --- Intake ---------------------------------------------------------------------------------


def create_requirement(
    db: Session,
    *,
    agency_id: uuid.UUID,
    actor: Actor,
    posting: PostingIn,
    source: JobSource,
    owner_user_id: uuid.UUID | None = None,
    source_id: uuid.UUID | None = None,
    raw_posting_id: uuid.UUID | None = None,
    gate_fingerprint: str | None = None,
) -> JobOrder:
    """Add one requirement to `db` and queue its parse. The caller commits.

    ingest.py calls this for each new BS1 raw posting (with its source and raw posting ids);
    the paste endpoint calls it for one.
    """
    lock(db, agency_id)
    received = now()
    posted = posting.posted_at if posting.posted_at and posting.posted_at <= received else None
    # What the source or the text says, until the parse reads it properly (it may change
    # these: they aren't locked).
    city, state = normalize.split_location(posting.location_text)
    if city is None and state is None:
        city, state = extract.posting_location(posting.text)
    title = normalize.clean_text(posting.title, 200) or extract.posting_title(posting.text)
    remote = (
        posting.remote
        or extract.remote_type(posting.location_text)
        or extract.posting_remote_type(posting.text)
    )
    job = JobOrder(
        id=uuid.uuid4(),
        kind=JobKind.EXTERNAL_REQUIREMENT,
        status=JobStatus.ACTIVE,
        source=source,
        owner_user_id=owner_user_id,
        description_raw=posting.text,
        parse_status=ParseStatus.QUEUED,
        received_at=received,
        activated_at=received,
        posted_at=posted,
        external_id=normalize.clean_text(posting.external_id, 500),
        title=title,
        city=city,
        state=state,
        remote_type=RemoteType(remote) if remote else None,
        expires_at=(posted or received) + timedelta(days=get_settings().requirement_fresh_days),
        source_id=source_id,
        raw_posting_id=raw_posting_id,
        gate_fingerprint=gate_fingerprint,
        edited_fields=[],
    )
    _apply_details(db, job, posting, actor)
    apply_classification(job)
    db.add(job)
    job.dedupe_group_id = find_group(db, job) or job.id
    log_activity(
        db,
        actor=actor,
        action="requirement.created",
        entity_type="job",
        entity_id=job.id,
        metadata={
            "via": source,
            "c2c": job.c2c_allowed,
            "vendor": job.vendor.company if job.vendor else None,
            "duplicate": job.dedupe_group_id != job.id,
            "source_id": source_id,
            "raw_posting_id": raw_posting_id,
        },
    )
    jobs.enqueue_parse(db, agency_id, job.id)
    return job


def paste_requirement(tenant: TenantContext, data: RequirementPasteIn) -> JobOrder:
    job = create_requirement(
        tenant.db,
        agency_id=tenant.agency_id,
        actor=tenant.actor,
        posting=PostingIn(text=data.text, posting_url=data.posting_url, posted_at=data.posted_at),
        source=JobSource.PASTE,
        owner_user_id=tenant.user_id,
    )
    tenant.db.commit()
    return get_requirement(tenant, job.id)


def after_parse(db: Session, job: JobOrder) -> None:
    """Called by the parse (jobs/pipeline.py) in its transaction: the parse wrote work
    authorization and C2C from the LLM, so the classifier's findings are put back, and a
    requirement still on its own is compared again now that its title and skills are known."""
    apply_classification(job)
    if job.dedupe_group_id == job.id and not _has_followers(db, job):
        lock(db, job.agency_id)
        group = find_group(db, job)
        if group is not None and group != job.id:
            job.dedupe_group_id = group
            log_activity(
                db,
                actor=Actor.system(),
                action="requirement.grouped",
                entity_type="job",
                entity_id=job.id,
                metadata={"group_id": group},
            )
    match_bench(db, job)


# --- Shared with the feed ------------------------------------------------------------------


def group_key() -> ColumnElement[uuid.UUID]:
    return func.coalesce(JobOrder.dedupe_group_id, JobOrder.id)


def seen_at() -> ColumnElement[datetime]:
    return func.coalesce(JobOrder.posted_at, JobOrder.received_at)


def _get(db: Session, job_id: uuid.UUID, *, lock: bool = False) -> JobOrder:
    stmt = select(JobOrder).where(
        JobOrder.id == job_id, JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    job = db.scalar(stmt.options(selectinload(JobOrder.vendor), selectinload(JobOrder.origin)))
    if job is None:
        raise NotFoundError("Requirement not found.")
    return job


def get_requirement(tenant: TenantContext, job_id: uuid.UUID) -> JobOrder:
    return _get(tenant.db, job_id)


def group_members(tenant: TenantContext, job: JobOrder) -> list[JobOrder]:
    """The other postings of the same role (all of them, open or not)."""
    return list(
        tenant.db.scalars(
            select(JobOrder)
            .where(group_key() == (job.dedupe_group_id or job.id), JobOrder.id != job.id)
            .options(selectinload(JobOrder.vendor), selectinload(JobOrder.origin))
            .order_by(seen_at().desc(), JobOrder.id)
        )
    )


def update_requirement(
    tenant: TenantContext, job_id: uuid.UUID, data: RequirementUpdateIn
) -> JobOrder:
    """A recruiter's corrections to the terms and apply details. Each field changed is locked
    against later reclassification."""
    db = tenant.db
    job = _get(db, job_id, lock=True)
    values = {name: getattr(data, name) for name in data.model_fields_set}
    for name in ("tax_terms", "work_auth_allowed", "work_auth_blocked"):
        if name in values:
            values[name] = sorted({str(v) for v in values[name] or []})
    if "apply_method" in values and values["apply_method"] is None:
        values["apply_method"] = ApplyMethod.UNKNOWN
    if values.get("expires_at") is not None and values["expires_at"] <= job.received_at:
        raise DomainError("The expiry date must be after the requirement was received.")
    changed = [name for name, value in values.items() if getattr(job, name) != value]
    if not changed:
        return get_requirement(tenant, job.id)
    for name in changed:
        setattr(job, name, values[name])
    blocked = set(job.work_auth_blocked)
    if blocked & set(job.work_auth_allowed):
        raise DomainError("A work authorization can't be both allowed and refused.")
    if "c2c_allowed" in changed:
        job.c2c_confidence = None if job.c2c_allowed is None else Decimal("1.00")
    lockable = set(CLASSIFIED_FIELDS) | set(EXTRACTED_FIELDS)
    job.edited_fields = sorted(set(job.edited_fields or []) | (lockable & set(changed)))
    log_activity(
        db,
        actor=tenant.actor,
        action="requirement.updated",
        entity_type="job",
        entity_id=job.id,
        metadata={"fields": sorted(changed)},
    )
    db.commit()
    return get_requirement(tenant, job.id)


def ungroup(tenant: TenantContext, job_id: uuid.UUID) -> JobOrder:
    """Take a requirement out of a group it was wrongly put in."""
    db = tenant.db
    lock(db, tenant.agency_id)
    job = _get(db, job_id, lock=True)
    followers = list(
        db.scalars(
            select(JobOrder)
            .where(JobOrder.dedupe_group_id == job.id, JobOrder.id != job.id)
            .order_by(JobOrder.received_at, JobOrder.id)
            .with_for_update()
        )
    )
    if job.dedupe_group_id in (None, job.id) and not followers:
        raise ConflictError("This requirement isn't grouped with any other.")
    previous = job.dedupe_group_id
    if followers:
        # The group was named after this requirement: the earliest other member takes over.
        for other in followers:
            other.dedupe_group_id = followers[0].id
    job.dedupe_group_id = job.id
    log_activity(
        db,
        actor=tenant.actor,
        action="requirement.ungrouped",
        entity_type="job",
        entity_id=job.id,
        # The group the other postings are in now (renamed when it was named after this one).
        metadata={
            "group_id": previous,
            "others_group_id": followers[0].id if followers else previous,
        },
    )
    db.commit()
    return get_requirement(tenant, job.id)
