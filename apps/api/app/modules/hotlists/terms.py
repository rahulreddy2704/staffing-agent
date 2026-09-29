"""What the bench filters read from a consultant and from a job order. No I/O.

ConsultantTerms come from the bench fields (BS0). RequirementTerms come from a job order:
C2's fields (work_auth_allowed, c2c_allowed, rates, location), plus the fields BS2 adds to
job_orders (kind, work_auth_blocked, tax_terms, third_party_ok, posted_at, expires_at).

BS2's columns are read with getattr() defaults, so this module works before and after BS2's
migration: until then every job is a client job order that never expires, with no blocked
visas and unstated tax terms. Once BS2 is merged, replace the getattr() calls with plain
attributes and use requirements/service.is_open() in open_condition().
"""

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import or_
from sqlalchemy.sql.elements import ColumnElement

from app.modules.candidates.models import Candidate, RateUnit, TaxTerm, WorkAuthorization
from app.modules.jobs.models import JobOrder, JobStatus, RemoteType

EXTERNAL_REQUIREMENT = "external_requirement"
CLIENT_JOB_ORDER = "client_job_order"


@dataclass(frozen=True, slots=True)
class ConsultantTerms:
    """A bench consultant's visa, tax terms, rate floor and location preferences."""

    visa: WorkAuthorization | None
    # TaxTerm values they accept; empty when nobody entered them (unknown).
    tax_terms: frozenset[str]
    # The least they'd take: the bench target minimum, else the rate they asked for (C1).
    rate_floor: Decimal | None
    rate_unit: RateUnit | None
    remote_only: bool
    relocation_ok: bool | None
    preferred_locations: tuple[str, ...]
    city: str | None
    state: str | None
    country: str | None

    @classmethod
    def from_candidate(cls, candidate: Candidate) -> "ConsultantTerms":
        floor, unit = candidate.target_rate_min, candidate.target_rate_unit
        if floor is None:
            floor, unit = candidate.rate_expectation, candidate.rate_unit
        return cls(
            visa=candidate.work_authorization,
            tax_terms=frozenset(candidate.tax_terms_ok or []),
            rate_floor=floor,
            rate_unit=unit if floor is not None else None,
            remote_only=bool(candidate.remote_only),
            relocation_ok=candidate.relocation_ok,
            preferred_locations=tuple(candidate.preferred_locations or []),
            city=candidate.city,
            state=candidate.state,
            country=candidate.country,
        )

    def fingerprint(self) -> str:
        return digest(asdict(self))


@dataclass(frozen=True, slots=True)
class RequirementTerms:
    """A job order's visa rules, tax terms, rate ceiling, location and freshness."""

    kind: str
    status: JobStatus
    # WorkAuthorization values; an empty allowed list means the job doesn't restrict it.
    visa_allowed: frozenset[str]
    visa_blocked: frozenset[str]
    # TaxTerm values the posting accepts; empty = not stated.
    tax_terms: frozenset[str]
    # C2's corp-to-corp flag: False means "no C2C", null means not stated.
    c2c_allowed: bool | None
    third_party_ok: bool | None
    # The most the job pays, in rate_unit: the pay ceiling, else the bill rate (as C3).
    pay_ceiling: Decimal | None
    bill_rate: Decimal | None
    rate_unit: RateUnit | None
    remote_type: RemoteType | None
    city: str | None
    state: str | None
    country: str | None
    expires_at: datetime | None

    @classmethod
    def from_job(cls, job: JobOrder) -> "RequirementTerms":
        return cls(
            kind=getattr(job, "kind", None) or CLIENT_JOB_ORDER,
            status=job.status,
            visa_allowed=frozenset(job.work_auth_allowed or []),
            visa_blocked=frozenset(getattr(job, "work_auth_blocked", None) or []),
            tax_terms=frozenset(getattr(job, "tax_terms", None) or []),
            c2c_allowed=job.c2c_allowed,
            third_party_ok=getattr(job, "third_party_ok", None),
            pay_ceiling=job.pay_rate_max,
            bill_rate=job.bill_rate,
            rate_unit=job.rate_unit,
            remote_type=job.remote_type,
            city=job.city,
            state=job.state,
            country=job.country,
            expires_at=getattr(job, "expires_at", None),
        )

    @property
    def is_requirement(self) -> bool:
        """An external C2C requirement (BS2), as opposed to the agency's own client job order."""
        return self.kind == EXTERNAL_REQUIREMENT

    @property
    def restricts_visa(self) -> bool:
        return bool(self.visa_allowed or self.visa_blocked)

    @property
    def refused_tax_terms(self) -> frozenset[str]:
        """Terms the posting rules out: C2C when it says "no C2C"."""
        return frozenset({TaxTerm.C2C.value}) if self.c2c_allowed is False else frozenset()

    @property
    def restricts_tax_terms(self) -> bool:
        return bool(self.tax_terms or self.refused_tax_terms)

    def fingerprint(self) -> str:
        return digest(asdict(self))


def is_requirement(job: JobOrder) -> bool:
    return (getattr(job, "kind", None) or CLIENT_JOB_ORDER) == EXTERNAL_REQUIREMENT


def posted_at(job: JobOrder) -> datetime:
    """When the opening appeared: the posting date for a requirement, else when it arrived."""
    return getattr(job, "posted_at", None) or job.received_at


def is_open(job: JobOrder, now: datetime) -> bool:
    """open_condition() for one loaded job."""
    expires = getattr(job, "expires_at", None)
    return job.status is JobStatus.ACTIVE and (expires is None or expires > now)


def open_condition(now: datetime) -> ColumnElement[bool]:
    """SQL: job orders a bench consultant can be put forward for today.

    Active, and not past expires_at when the column exists (BS2). On-hold jobs are left out:
    a hotlist is what to act on now."""
    condition: ColumnElement[bool] = JobOrder.status == JobStatus.ACTIVE
    expires = getattr(JobOrder, "expires_at", None)
    if expires is not None:
        condition = condition & or_(expires.is_(None), expires > now)
    return condition


def digest(values: dict[str, Any]) -> str:
    def default(value: object) -> object:
        if isinstance(value, frozenset | set):
            return sorted(value)
        return str(value)

    return hashlib.sha256(json.dumps(values, default=default, sort_keys=True).encode()).hexdigest()
