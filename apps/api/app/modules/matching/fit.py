"""Does a bench consultant fit a job order's terms? The bench hard filters, as pure functions.

Each check returns passed True (fits), False (blocked) or None (a value is missing, so it
can't be checked), with a one-line reason a recruiter can read. Matching (both directions)
drops a consultant when any check is False and flags the ones to confirm; BS4's checklist
shows the same checks and reasons.

- visa: the consultant's work authorization must not be blocked ("no H1B") and, when the job
  lists the ones it accepts ("USC/GC only"), must be one of them (rule 17).
- tax_terms: the consultant must accept at least one term the job allows. "No C2C" rules
  C2C out; a posting that lists terms allows only those (rule 17).
- rate: the consultant's minimum, in the job's unit, must be within the pay ceiling plus
  RATE_LEEWAY (or the bill rate when there's no ceiling), as in C3.
- location: remote-only consultants never see onsite or hybrid jobs. Onsite and hybrid jobs
  need the consultant in the job's state (or city), a preferred location that matches, or a
  confirmed willingness to relocate.
- open: the job isn't on hold or closed, and hasn't passed expires_at (BS2).

Unknown values pass, flagged, as in C3: a consultant with no visa on file isn't hidden, but
the match says to confirm it. Only a known conflict blocks.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal

from app.modules.candidates import normalize
from app.modules.candidates.models import RateUnit, TaxTerm, WorkAuthorization
from app.modules.jobs.models import JobStatus, RemoteType
from app.modules.matching.filters import RATE_LEEWAY, rate_in_unit
from app.modules.matching.terms import ConsultantTerms, RequirementTerms

CheckName = Literal["visa", "tax_terms", "rate", "location", "open"]
CHECKS: tuple[CheckName, ...] = ("visa", "tax_terms", "rate", "location", "open")

VISA_LABELS = {
    WorkAuthorization.US_CITIZEN: "US citizen",
    WorkAuthorization.GREEN_CARD: "Green card",
    WorkAuthorization.GC_EAD: "GC EAD",
    WorkAuthorization.H1B: "H-1B",
    WorkAuthorization.H4_EAD: "H4 EAD",
    WorkAuthorization.L2_EAD: "L2 EAD",
    WorkAuthorization.OPT_EAD: "OPT EAD",
    WorkAuthorization.STEM_OPT_EAD: "STEM OPT EAD",
    WorkAuthorization.CPT: "CPT",
    WorkAuthorization.TN: "TN",
    WorkAuthorization.OTHER: "Other",
}
TAX_TERM_LABELS = {TaxTerm.C2C: "C2C", TaxTerm.W2: "W2", TaxTerm.TEN99: "1099"}
OPEN_STATUSES = frozenset({JobStatus.ACTIVE, JobStatus.ON_HOLD})
# A preferred location that means "anywhere in the US".
_ANYWHERE = frozenset(
    {"anywhere", "any", "any location", "anywhere in us", "anywhere in usa", "anywhere in the us",
     "nationwide", "open", "open to all", "us", "usa", "united states"}
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Check:
    name: CheckName
    # True fits, False blocks, None can't be checked (a value is missing).
    passed: bool | None
    reason: str
    # Set when the consultant passed but a recruiter should confirm something.
    flag: str | None = None


@dataclass(frozen=True, slots=True)
class Fit:
    checks: tuple[Check, ...]

    @property
    def blocked_by(self) -> CheckName | None:
        """The first check that failed, or None when nothing blocks."""
        return next((check.name for check in self.checks if check.passed is False), None)

    @property
    def eligible(self) -> bool:
        return self.blocked_by is None

    @property
    def flags(self) -> list[str]:
        return [check.flag for check in self.checks if check.flag]

    def check(self, name: CheckName) -> Check:
        return next(check for check in self.checks if check.name == name)


def _visa_label(value: str) -> str:
    try:
        return VISA_LABELS[WorkAuthorization(value)]
    except ValueError:
        return value


def _labels(values: frozenset[str], label: Callable[[str], str]) -> str:
    return "/".join(sorted(label(v) for v in values))


def _terms_label(value: str) -> str:
    try:
        return TAX_TERM_LABELS[TaxTerm(value)]
    except ValueError:
        return value


def visa(consultant: ConsultantTerms, job: RequirementTerms) -> Check:
    if not job.restricts_visa:
        return Check("visa", True, "No visa restriction")
    if consultant.visa is None:
        return Check(
            "visa", None, "Visa not on file; the job restricts it", "work_authorization_unknown"
        )
    mine = _visa_label(consultant.visa)
    if consultant.visa in job.visa_blocked:
        return Check(
            "visa", False, f"{mine} is excluded (no {_labels(job.visa_blocked, _visa_label)})"
        )
    if job.visa_allowed and consultant.visa not in job.visa_allowed:
        return Check(
            "visa",
            False,
            f"Accepts {_labels(job.visa_allowed, _visa_label)} only; consultant is {mine}",
        )
    return Check("visa", True, f"{mine} accepted")


def tax_terms(consultant: ConsultantTerms, job: RequirementTerms) -> Check:
    if not job.restricts_tax_terms:
        return Check("tax_terms", None, "Tax terms not stated")
    if not consultant.tax_terms:
        return Check("tax_terms", None, "Consultant's tax terms not on file", "tax_terms_unknown")
    usable = consultant.tax_terms - job.refused_tax_terms
    if job.tax_terms:
        usable &= job.tax_terms
    mine = _labels(consultant.tax_terms, _terms_label)
    if not usable:
        if job.tax_terms:
            allowed = _labels(job.tax_terms, _terms_label)
            return Check("tax_terms", False, f"{allowed} only; consultant takes {mine}")
        return Check("tax_terms", False, f"No C2C; consultant takes {mine} only")
    return Check("tax_terms", True, f"{_labels(usable, _terms_label)} works for both")


def _money(value: Decimal, unit: RateUnit) -> str:
    text = f"{value:,.2f}".removesuffix(".00")
    return f"${text}/{'hr' if unit is RateUnit.HOUR else 'yr'}"


def rate(consultant: ConsultantTerms, job: RequirementTerms) -> Check:
    if consultant.rate_floor is None or consultant.rate_unit is None:
        return Check("rate", None, "No target rate on file")
    unit = job.rate_unit
    ceiling = job.pay_ceiling if job.pay_ceiling is not None else job.bill_rate
    if unit is None or ceiling is None:
        return Check("rate", None, "The job doesn't state a rate")
    limit = job.pay_ceiling * (1 + RATE_LEEWAY) if job.pay_ceiling is not None else ceiling
    floor = rate_in_unit(consultant.rate_floor, consultant.rate_unit, unit)
    shown = f"{_money(floor, unit)} minimum"
    if floor > limit:
        return Check("rate", False, f"{shown} is above the job's {_money(ceiling, unit)}")
    if floor > ceiling:
        return Check(
            "rate",
            True,
            f"{shown} is within 10% of the job's {_money(ceiling, unit)}",
            "rate_above_max",
        )
    return Check("rate", True, f"{shown} fits the job's {_money(ceiling, unit)}")


def _place(city: str | None, state: str | None) -> str:
    return ", ".join(part for part in (city, state) if part) or "an unknown location"


def _same_place(consultant: ConsultantTerms, job: RequirementTerms) -> bool:
    if job.state:
        return consultant.state == job.state
    return bool(job.city and consultant.city and consultant.city.lower() == job.city.lower())


def preferred_match(consultant: ConsultantTerms, job: RequirementTerms) -> str | None:
    """The first preferred location that covers the job's city or state."""
    for preference in consultant.preferred_locations:
        wanted = " ".join(preference.lower().replace(".", "").split())
        if wanted in _ANYWHERE:
            if job.country in (None, "US"):
                return preference
            continue
        city, state = normalize.split_location(preference)
        if state and job.state == state:
            if city is None or job.city is None or city.lower() == job.city.lower():
                return preference
        elif city and not state and job.city and city.lower() == job.city.lower():
            return preference
    return None


def location(consultant: ConsultantTerms, job: RequirementTerms) -> Check:
    if job.remote_type is RemoteType.REMOTE:
        if consultant.country and job.country and consultant.country != job.country:
            return Check(
                "location",
                False,
                f"Remote in {job.country} only; consultant is in {consultant.country}",
            )
        return Check("location", True, "Remote job")
    arrangement = job.remote_type.value if job.remote_type else "onsite or hybrid"
    if consultant.remote_only:
        if job.remote_type is None:
            return Check(
                "location",
                None,
                "Consultant wants remote only; the job doesn't say",
                "remote_unknown",
            )
        return Check("location", False, f"Consultant wants remote only; the job is {arrangement}")
    where = _place(job.city, job.state)
    if not job.state and not job.city:
        return Check("location", None, "The job's location isn't stated")
    if _same_place(consultant, job):
        return Check("location", True, f"Based in {_place(consultant.city, consultant.state)}")
    preference = preferred_match(consultant, job)
    if preference is not None:
        return Check("location", True, f"Prefers {preference}")
    if consultant.relocation_ok:
        return Check("location", True, f"Open to relocating to {where}", "relocation")
    if not consultant.state and not consultant.city:
        return Check("location", None, "Consultant's location not on file", "location_unknown")
    based = _place(consultant.city, consultant.state)
    why = (
        "not open to relocating" if consultant.relocation_ok is False else "relocation not on file"
    )
    return Check(
        "location", False, f"Based in {based}; the job is {arrangement} in {where} ({why})"
    )


def open_now(job: RequirementTerms, now: datetime) -> Check:
    if job.status not in OPEN_STATUSES:
        return Check("open", False, f"The job is {job.status.value.replace('_', ' ')}")
    if job.expires_at is not None and job.expires_at <= now:
        return Check("open", False, f"Expired {job.expires_at:%b %d}")
    return Check("open", True, "Open")


def evaluate(consultant: ConsultantTerms, job: RequirementTerms, *, now: datetime) -> Fit:
    """Every check, in CHECKS order (the first failure is the reason a match is excluded)."""
    return Fit(
        (
            visa(consultant, job),
            tax_terms(consultant, job),
            rate(consultant, job),
            location(consultant, job),
            open_now(job, now),
        )
    )
