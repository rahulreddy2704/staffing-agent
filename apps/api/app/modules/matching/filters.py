"""Stage 1, hard filters: a candidate who fails one is never ranked for the job.

- status: only active candidates (not placed, inactive or do-not-use);
- opted out: not reachable, because they opted out of email and never agreed to SMS;
- work authorization: when the job restricts it, the candidate's must be allowed;
- location: for onsite and hybrid jobs, the candidate must be in the job's state;
- rate: what the candidate asks, in the job's unit, must be within the pay ceiling plus
  RATE_LEEWAY. Without a pay ceiling the bill rate is the limit, with no leeway (the agency
  can't pay more than it bills).

Unknown values pass and are flagged on the match instead (flags()): a resume that doesn't
state work authorization shouldn't hide an otherwise strong candidate.

An external requirement (BS2, `criteria.requirement`) is matched against the bench instead,
with the bench filters in matching/fit.py (matching/bench.py); these SQL filters aren't used.
"""

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, func, literal, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.modules.candidates.models import Candidate, CandidateStatus, RateUnit, WorkAuthorization
from app.modules.jobs.models import EmploymentType, JobOrder, RemoteType
from app.modules.matching import terms
from app.modules.matching.terms import RequirementTerms

HOURS_PER_YEAR = Decimal(2080)
RATE_LEEWAY = Decimal("0.10")

EXCLUSION_REASONS = ("status", "opted_out", "work_authorization", "location", "rate")


@dataclass(frozen=True)
class JobCriteria:
    """What matching reads from a job order."""

    job_id: uuid.UUID
    title: str
    must_have: tuple[str, ...]
    nice_to_have: tuple[str, ...]
    min_years: Decimal | None
    city: str | None
    state: str | None
    country: str | None
    remote_type: RemoteType | None
    employment_type: EmploymentType | None
    pay_ceiling: Decimal | None
    bill_rate: Decimal | None
    rate_unit: RateUnit | None
    work_auth_allowed: tuple[str, ...]
    description: str
    # Set for an external requirement: only bench consultants are matched, on these terms.
    requirement: RequirementTerms | None = None

    @classmethod
    def from_job(cls, job: JobOrder) -> "JobCriteria":
        return cls(
            job_id=job.id,
            title=job.title or "",
            must_have=tuple(job.must_have_skills or []),
            nice_to_have=tuple(job.nice_to_have_skills or []),
            min_years=job.min_years_experience,
            city=job.city,
            state=job.state,
            country=job.country,
            remote_type=job.remote_type,
            employment_type=job.employment_type,
            pay_ceiling=job.pay_rate_max,
            bill_rate=job.bill_rate,
            rate_unit=job.rate_unit,
            work_auth_allowed=tuple(sorted(job.work_auth_allowed or [])),
            description=job.description_raw or "",
            requirement=RequirementTerms.from_job(job) if terms.is_requirement(job) else None,
        )

    @property
    def onsite(self) -> bool:
        """Onsite or hybrid: the candidate has to get to the office."""
        return self.remote_type is not RemoteType.REMOTE

    @property
    def rate_limit(self) -> Decimal | None:
        if self.rate_unit is None:
            return None
        if self.pay_ceiling is not None:
            return self.pay_ceiling * (1 + RATE_LEEWAY)
        return self.bill_rate

    def fingerprint(self) -> str:
        """Changes when any field matching reads changes (the results are then out of date)."""
        values = asdict(self) | {
            "job_id": str(self.job_id),
            # Its own digest: sets would serialize in a different order in each process.
            "requirement": self.requirement.fingerprint() if self.requirement else None,
        }
        return hashlib.sha256(json.dumps(values, default=str, sort_keys=True).encode()).hexdigest()


def rate_in_unit(rate: Decimal, unit: RateUnit, target: RateUnit) -> Decimal:
    if unit is target:
        return rate
    return rate * HOURS_PER_YEAR if unit is RateUnit.HOUR else rate / HOURS_PER_YEAR


def _converted_rate(target: RateUnit) -> ColumnElement[Any]:
    return case(
        (Candidate.rate_unit == target, Candidate.rate_expectation),
        (Candidate.rate_unit == RateUnit.HOUR, Candidate.rate_expectation * HOURS_PER_YEAR),
        else_=Candidate.rate_expectation / HOURS_PER_YEAR,
    )


def exclusion_reason(criteria: JobCriteria, *, reachable: bool = True) -> ColumnElement[Any]:
    """SQL: the first hard filter a candidate fails, or NULL when they pass them all.

    `reachable=False` leaves out the opted-out filter, for a caller that lists the people it
    won't contact (reactivation's preview) and says why."""
    whens: list[tuple[ColumnElement[bool], ColumnElement[str]]] = [
        (Candidate.status != CandidateStatus.ACTIVE, literal("status")),
    ]
    if reachable:
        whens.append(
            (
                and_(Candidate.email_opt_out.is_(True), Candidate.sms_opt_in.is_(False)),
                literal("opted_out"),
            )
        )
    if criteria.work_auth_allowed:
        allowed = [WorkAuthorization(value) for value in criteria.work_auth_allowed]
        whens.append(
            (
                and_(
                    Candidate.work_authorization.is_not(None),
                    Candidate.work_authorization.not_in(allowed),
                ),
                literal("work_authorization"),
            )
        )
    location = _location_mismatch(criteria)
    if location is not None:
        whens.append((location, literal("location")))
    limit = criteria.rate_limit
    if limit is not None and criteria.rate_unit is not None:
        whens.append(
            (
                and_(
                    Candidate.rate_expectation.is_not(None),
                    _converted_rate(criteria.rate_unit) > limit,
                ),
                literal("rate"),
            )
        )
    return case(*whens, else_=None)


def _location_mismatch(criteria: JobCriteria) -> ColumnElement[bool] | None:
    if criteria.onsite and criteria.state:
        return and_(Candidate.state.is_not(None), Candidate.state != criteria.state)
    if criteria.onsite and criteria.city:
        return and_(
            Candidate.city.is_not(None), func.lower(Candidate.city) != criteria.city.lower()
        )
    if not criteria.onsite and criteria.country:
        return and_(Candidate.country.is_not(None), Candidate.country != criteria.country)
    return None


def eligible(criteria: JobCriteria, *, reachable: bool = True) -> ColumnElement[bool]:
    return exclusion_reason(criteria, reachable=reachable).is_(None)


@dataclass(frozen=True, slots=True)
class FilterCounts:
    total: int
    eligible: int
    excluded: dict[str, int]


def count_exclusions(db: Session, criteria: JobCriteria) -> FilterCounts:
    reason = exclusion_reason(criteria).label("reason")
    rows = db.execute(select(reason, func.count()).select_from(Candidate).group_by(reason))
    excluded = {name: 0 for name in EXCLUSION_REASONS}
    passed = 0
    for name, count in rows:
        if name is None:
            passed = count
        else:
            excluded[name] = count
    return FilterCounts(total=passed + sum(excluded.values()), eligible=passed, excluded=excluded)


def flags(criteria: JobCriteria, candidate: Candidate) -> list[str]:
    """What a recruiter should confirm: values the filters let through because they're unknown,
    and a rate inside the leeway but above the ceiling."""
    result = []
    if criteria.work_auth_allowed and candidate.work_authorization is None:
        result.append("work_authorization_unknown")
    if criteria.onsite and candidate.state is None and candidate.city is None:
        result.append("location_unknown")
    if (
        criteria.pay_ceiling is not None
        and criteria.rate_unit is not None
        and candidate.rate_expectation is not None
        and candidate.rate_unit is not None
        and rate_in_unit(candidate.rate_expectation, candidate.rate_unit, criteria.rate_unit)
        > criteria.pay_ceiling
    ):
        result.append("rate_above_max")
    return result
