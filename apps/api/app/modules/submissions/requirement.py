"""What applying needs to know about a requirement, and where to apply.

BS2 adds the requirement columns to job_orders (kind, apply_method, posting_url, vendor_id,
vendor_contact_email, vendor_contact_name, end_client, dedupe_group_id). This module is the
only place BS5 reads them. Until BS2's migration is merged, getattr() falls back to None, so
applying still works (with what the recruiter types in) and nothing here imports BS2's code.
Once BS2 is merged, replace the getattr() calls with plain attribute access.
"""

import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.jobs.models import JobOrder
from app.modules.submissions.models import ApplyMethod

EXTERNAL_REQUIREMENT = "external_requirement"

# Job boards and applicant tracking systems, by domain, for the "Apply on <site>" button.
_SITES = {
    "dice.com": "Dice",
    "indeed.com": "Indeed",
    "linkedin.com": "LinkedIn",
    "monster.com": "Monster",
    "ziprecruiter.com": "ZipRecruiter",
    "glassdoor.com": "Glassdoor",
    "careerbuilder.com": "CareerBuilder",
    "greenhouse.io": "Greenhouse",
    "lever.co": "Lever",
    "myworkdayjobs.com": "Workday",
    "smartrecruiters.com": "SmartRecruiters",
    "icims.com": "iCIMS",
}


@dataclass(frozen=True, slots=True)
class RequirementFacts:
    is_requirement: bool
    apply_method: ApplyMethod | None
    posting_url: str | None
    vendor_id: uuid.UUID | None
    vendor_contact_email: str | None
    vendor_contact_name: str | None
    end_client: str | None
    dedupe_group_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class ApplyTarget:
    method: ApplyMethod
    # Where the recruiter applies (null for email, or when the requirement has no link).
    url: str | None
    # The site's name ("Dice"), from the link's domain.
    site: str | None
    # The button text: "Apply on Dice", "Email vendor", ...
    label: str


def _text(job: JobOrder, name: str) -> str | None:
    value: Any = getattr(job, name, None)
    if not isinstance(value, str):
        return None
    return value.strip() or None


def safe_url(url: str | None) -> str | None:
    """The link if it's http(s); anything else (javascript:, data:, file:) is dropped, because
    postings come from outside and the link is opened in the recruiter's browser."""
    if not url:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    return url.strip()


def facts(job: JobOrder) -> RequirementFacts:
    method = getattr(job, "apply_method", None)
    vendor_id = getattr(job, "vendor_id", None)
    group = getattr(job, "dedupe_group_id", None)
    return RequirementFacts(
        is_requirement=getattr(job, "kind", None) == EXTERNAL_REQUIREMENT,
        apply_method=ApplyMethod(method) if method else None,
        posting_url=safe_url(_text(job, "posting_url")),
        vendor_id=vendor_id if isinstance(vendor_id, uuid.UUID) else None,
        vendor_contact_email=_text(job, "vendor_contact_email"),
        vendor_contact_name=_text(job, "vendor_contact_name"),
        end_client=_text(job, "end_client"),
        dedupe_group_id=group if isinstance(group, uuid.UUID) else None,
    )


def same_role_job_ids(db: Session, job: JobOrder) -> list[uuid.UUID]:
    """This job and every other posting of the same role (BS2 groups them by dedupe_group_id)."""
    group = facts(job).dedupe_group_id
    column = getattr(JobOrder, "dedupe_group_id", None)
    if group is None or column is None:
        return [job.id]
    return sorted(set(db.scalars(select(JobOrder.id).where(column == group))) | {job.id})


def site_name(url: str | None) -> str | None:
    """The job board or careers site a link points at: "Dice", or the bare host."""
    url = safe_url(url)
    if not url:
        return None
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    if not host:
        return None
    for domain, name in _SITES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return host


def resolve_method(
    requirement: RequirementFacts, posting_url: str | None, vendor_email: str | None
) -> ApplyMethod:
    """The requirement's own apply method, or a guess from what's known about it."""
    if requirement.apply_method is not None and requirement.apply_method != ApplyMethod.UNKNOWN:
        return requirement.apply_method
    if posting_url:
        linkedin = site_name(posting_url) == "LinkedIn"
        return ApplyMethod.EASY_APPLY if linkedin else ApplyMethod.PORTAL
    if vendor_email:
        return ApplyMethod.EMAIL
    return ApplyMethod.UNKNOWN


def apply_target(method: ApplyMethod, posting_url: str | None) -> ApplyTarget:
    posting_url = safe_url(posting_url)
    if method == ApplyMethod.EMAIL:
        return ApplyTarget(method, None, None, "Email vendor")
    site = site_name(posting_url)
    if posting_url and site:
        return ApplyTarget(method, posting_url, site, f"Apply on {site}")
    # Nothing to open: the recruiter applies however the vendor asked, then records it.
    return ApplyTarget(method, None, None, "Record application")
