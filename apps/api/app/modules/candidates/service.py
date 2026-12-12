"""Candidates: search and filters, the profile, edits and the activity timeline. No HTTP here.

Resume uploads and parsing live in resumes.py, CSV imports in imports.py, duplicate matching
in dedup.py.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import Select, and_, any_, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events import service as events
from app.events.activity import log_activity
from app.events.models import Activity
from app.modules.bench import membership
from app.modules.candidates import embedding, normalize
from app.modules.candidates.models import (
    Candidate,
    CandidateResume,
    CandidateStatus,
    ConsentSource,
    ResumeStatus,
    WorkAuthorization,
)
from app.modules.candidates.schemas import CandidateUpdateIn
from app.modules.matching import service as matching
from app.modules.nudges import timeline as nudges


@dataclass
class CandidateFilters:
    q: str | None = None
    skills: list[str] = field(default_factory=list)
    location: str | None = None
    work_authorization: list[WorkAuthorization] = field(default_factory=list)
    status: list[CandidateStatus] = field(default_factory=list)
    contacted_since: datetime | None = None
    not_contacted_since: datetime | None = None
    never_contacted: bool = False
    # True: only consultants on the bench; False: only candidates who aren't.
    bench: bool | None = None
    sort: str = "relevance"
    limit: int = 25
    offset: int = 0


@dataclass(frozen=True, slots=True)
class CandidateDetail:
    candidate: Candidate
    resumes: list[CandidateResume]
    profile: dict[str, Any] | None


def keyword_condition(q: str) -> Any:
    """Matches name, title, skills, location and summary (full-text), any resume's text,
    an exact skill (so "C++" works), or an exact email or phone."""
    english = func.websearch_to_tsquery("english", q)
    simple = func.websearch_to_tsquery("simple", q)
    in_resume = exists(
        select(CandidateResume.id).where(
            CandidateResume.candidate_id == Candidate.id,
            CandidateResume.search_vector.op("@@")(english),
        )
    )
    conditions = [
        Candidate.search_vector.op("@@")(english),
        Candidate.search_vector.op("@@")(simple),
        in_resume,
        any_(Candidate.skill_keys) == q.strip().lower(),
    ]
    if email := normalize.normalize_email(q):
        conditions.append(any_(Candidate.emails) == email)
    if phone := normalize.normalize_phone(q):
        conditions.append(any_(Candidate.phones) == phone)
    return or_(*conditions)


def _location_condition(location: str) -> Any:
    city, state = normalize.split_location(location)
    if city and state:
        return and_(Candidate.city.icontains(city, autoescape=True), Candidate.state == state)
    if state:  # a recognized US state
        return or_(Candidate.state == state, Candidate.city.icontains(location, autoescape=True))
    text = normalize.clean_text(location) or ""
    return or_(
        Candidate.city.icontains(text, autoescape=True),
        Candidate.state.icontains(text, autoescape=True),
        Candidate.country.icontains(text, autoescape=True),
    )


def _filtered(filters: CandidateFilters) -> Select[tuple[Candidate]]:
    stmt = select(Candidate)
    q = normalize.clean_text(filters.q, 200)
    if q:
        stmt = stmt.where(keyword_condition(q))
    skills = [s.lower() for s in normalize.normalize_skills(list(filters.skills))]
    if skills:
        stmt = stmt.where(Candidate.skill_keys.contains(skills))  # all of them
    if filters.location and normalize.clean_text(filters.location):
        stmt = stmt.where(_location_condition(filters.location))
    if filters.work_authorization:
        stmt = stmt.where(Candidate.work_authorization.in_(filters.work_authorization))
    if filters.status:
        stmt = stmt.where(Candidate.status.in_(filters.status))
    if filters.contacted_since:
        stmt = stmt.where(Candidate.last_contacted_at >= filters.contacted_since)
    if filters.not_contacted_since:
        stmt = stmt.where(
            or_(
                Candidate.last_contacted_at.is_(None),
                Candidate.last_contacted_at < filters.not_contacted_since,
            )
        )
    if filters.never_contacted:
        stmt = stmt.where(Candidate.last_contacted_at.is_(None))
    if filters.bench is not None:
        stmt = stmt.where(Candidate.is_bench.is_(filters.bench))
    return stmt


def list_candidates(
    tenant: TenantContext, filters: CandidateFilters
) -> tuple[list[Candidate], int]:
    stmt = _filtered(filters)
    total = tenant.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    q = normalize.clean_text(filters.q, 200)
    if filters.sort == "name":
        stmt = stmt.order_by(Candidate.name_key, Candidate.id)
    elif filters.sort == "relevance" and q:
        rank = func.ts_rank(Candidate.search_vector, func.websearch_to_tsquery("english", q))
        stmt = stmt.order_by(rank.desc(), Candidate.updated_at.desc(), Candidate.id)
    else:
        stmt = stmt.order_by(Candidate.updated_at.desc(), Candidate.id)
    items = tenant.db.scalars(stmt.limit(filters.limit).offset(filters.offset))
    return list(items), total


def _get(db: Session, candidate_id: uuid.UUID) -> Candidate:
    candidate = db.scalar(
        select(Candidate)
        .where(Candidate.id == candidate_id)
        .options(selectinload(Candidate.marketing_owner))
        .execution_options(populate_existing=True)
    )
    if candidate is None:
        raise NotFoundError("Candidate not found.")
    return candidate


def get_candidate(tenant: TenantContext, candidate_id: uuid.UUID) -> CandidateDetail:
    candidate = _get(tenant.db, candidate_id)
    resumes = list(
        tenant.db.scalars(
            select(CandidateResume)
            .where(CandidateResume.candidate_id == candidate.id)
            .order_by(
                CandidateResume.version.desc().nulls_last(), CandidateResume.created_at.desc()
            )
        )
    )
    current = next((r for r in resumes if r.status is ResumeStatus.PARSED), None)
    profile = None
    if current and current.parsed_json:
        profile = {
            key: current.parsed_json.get(key) or []
            for key in ("work_history", "education", "certifications")
        }
    return CandidateDetail(candidate, resumes, profile)


def _conflicting_candidate(
    db: Session, candidate_id: uuid.UUID, column: Any, values: list[str]
) -> Candidate | None:
    if not values:
        return None
    return db.scalar(
        select(Candidate).where(column.overlap(values), Candidate.id != candidate_id).limit(1)
    )


def update_candidate(
    tenant: TenantContext, candidate_id: uuid.UUID, data: CandidateUpdateIn
) -> Candidate:
    """Apply a recruiter's edits. Edited fields are locked against later parses and imports."""
    db = tenant.db
    candidate = db.scalar(select(Candidate).where(Candidate.id == candidate_id).with_for_update())
    if candidate is None:
        raise NotFoundError("Candidate not found.")
    changes = data.normalized_changes()
    for column, name, label in (
        (Candidate.emails, "emails", "email"),
        (Candidate.phones, "phones", "phone number"),
    ):
        if name in changes:
            other = _conflicting_candidate(db, candidate.id, column, changes[name])
            if other is not None:
                raise ConflictError(f"Another candidate, {other.full_name}, has this {label}.")

    # Bench membership and status have their own rules and activities (bench/membership.py).
    is_bench = changes.pop("is_bench", None)
    bench_status = changes.pop("bench_status", None)
    if "bench_status" in data.model_fields_set and bench_status is None and is_bench is not False:
        raise DomainError("Choose a bench status, or remove the consultant from the bench.")
    joining = not candidate.is_bench and (is_bench is True or bench_status is not None)
    since = changes.pop("bench_since", None) if joining or is_bench is False else None
    if "marketing_owner_user_id" in changes:
        membership.check_owner(db, changes["marketing_owner_user_id"])
    membership.target_rate_unit_default(changes, candidate)

    changed = [name for name, value in changes.items() if getattr(candidate, name) != value]
    for name in changed:
        setattr(candidate, name, changes[name])
    if "skills" in changed and candidate.is_bench:
        from app.modules.requirements import gate

        gate.queue_regate(db, candidate.agency_id)  # BS8b: a held posting may now fit
    if "sms_opt_in" in changed and candidate.sms_opt_in:
        candidate.record_sms_consent(ConsentSource.MANUAL, tenant.user_id)
    moved = membership.set_membership(
        db, tenant.actor, candidate, is_bench=is_bench, status=bench_status, since=since
    )
    membership.check_fields(candidate)
    if not changed and not moved:
        return _get(db, candidate.id)
    if "full_name" in changed:
        candidate.name_key = normalize.name_key(candidate.full_name)
    if changed:
        # The rate and its unit are one field for locking.
        locked = {"rate_expectation" if name == "rate_unit" else name for name in changed}
        candidate.edited_fields = sorted(set(candidate.edited_fields or []) | locked)
        log_activity(
            db,
            actor=tenant.actor,
            action="candidate.updated",
            entity_type="candidate",
            entity_id=candidate.id,
            metadata={"fields": sorted(changed)},
        )
    if embedding.EMBEDDED_FIELDS & set(changed):
        embedding.enqueue_embedding(db, tenant.agency_id, [candidate.id])
    db.commit()
    return _get(db, candidate.id)


def candidate_activity(
    tenant: TenantContext, candidate_id: uuid.UUID, *, limit: int, before_id: uuid.UUID | None
) -> list[tuple[Activity, str | None]]:
    candidate = _get(tenant.db, candidate_id)
    resume_ids = tenant.db.scalars(
        select(CandidateResume.id).where(CandidateResume.candidate_id == candidate.id)
    )
    entities = [
        ("candidate", candidate.id),
        *(("resume", rid) for rid in resume_ids),
        *matching.candidate_match_entities(tenant.db, candidate.id),
        *nudges.candidate_entities(tenant.db, candidate.id),
    ]
    return events.list_activities(
        tenant.db, is_admin=tenant.is_admin, limit=limit, before_id=before_id, entities=entities
    )
