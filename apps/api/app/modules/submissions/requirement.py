"""Where to apply for a requirement, and which postings are the same role.

A requirement is a job order with kind = external_requirement (BS2). Its posting link comes
from outside (a vendor email, a job board), so it's only used when it's http(s).
"""

import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.jobs.models import ApplyMethod, JobOrder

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
class ApplyTarget:
    method: ApplyMethod
    # Where the recruiter applies (null for email, or when there's no usable link).
    url: str | None
    # The site's name ("Dice"), from the link's domain.
    site: str | None
    # The button text: "Apply on Dice", "Email vendor", ...
    label: str


def safe_url(url: str | None) -> str | None:
    """The link if it's http(s); anything else (javascript:, data:, file:) is dropped, because
    postings come from outside and the link is opened in the recruiter's browser."""
    if not url or not url.strip():
        return None
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    return url


def site_name(url: str | None) -> str | None:
    """The job board or careers site a link points at: "Dice", or the bare host."""
    url = safe_url(url)
    if not url:
        return None
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    for domain, name in _SITES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return host or None


def resolve_method(job: JobOrder, vendor_email: str | None) -> ApplyMethod:
    """The requirement's apply method, or a guess from what's known (a client job order, or a
    requirement BS2 couldn't tell)."""
    if job.apply_method is not None and job.apply_method != ApplyMethod.UNKNOWN:
        return ApplyMethod(job.apply_method)
    if safe_url(job.posting_url):
        linkedin = site_name(job.posting_url) == "LinkedIn"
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


def same_role_job_ids(db: Session, job: JobOrder) -> list[uuid.UUID]:
    """This job and every other vendor's posting of the same role (BS2's dedupe group)."""
    if job.dedupe_group_id is None:
        return [job.id]
    ids = set(
        db.scalars(select(JobOrder.id).where(JobOrder.dedupe_group_id == job.dedupe_group_id))
    )
    return sorted(ids | {job.id})
