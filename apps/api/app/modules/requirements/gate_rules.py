"""The BS8 intake gate's rules. Pure functions, no I/O, no AI (ADR 024).

A raw posting is read with the same rule-based readers the intake already uses (classifier,
extractor, skill vocabulary), then the steps run in order and the first failure is the reason:

  stale, not_us, w2_only, no_third_party, duplicate, empty_bench / no_bench_fit

A posting that passes every step is an intake candidate. The gate never decides from protected
attributes (rule 7), and it reuses the bench filters in matching/fit.py (rule 17).
"""

import hashlib
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.modules.candidates import normalize
from app.modules.jobs.models import JobStatus
from app.modules.matching import fit, skills
from app.modules.matching.terms import EXTERNAL_REQUIREMENT, ConsultantTerms, RequirementTerms
from app.modules.requirements import classifier, extract
from app.modules.requirements.postings import posting_in
from app.modules.sources.models import AdapterKind, RawPosting

REASON_STALE = "stale"
REASON_NOT_US = "not_us"
REASON_W2_ONLY = "w2_only"
REASON_NO_THIRD_PARTY = "no_third_party"
REASON_DUPLICATE = "duplicate"
REASON_EMPTY_BENCH = "empty_bench"
REASON_NO_BENCH_FIT = "no_bench_fit"
REASONS = (
    REASON_STALE,
    REASON_NOT_US,
    REASON_W2_ONLY,
    REASON_NO_THIRD_PARTY,
    REASON_DUPLICATE,
    REASON_EMPTY_BENCH,
    REASON_NO_BENCH_FIT,
)
# Reasons whose posting text is kept for 72 hours (the BS8b re-check). All others lose it now.
KEEP_TEXT_REASONS = frozenset({REASON_NO_BENCH_FIT, REASON_EMPTY_BENCH})
# Countries named in a location line that make a posting non-US (location text only: the body
# often mentions other countries in passing).
_NON_US = re.compile(
    r"\b(india|canada|united kingdom|uk|england|germany|philippines|mexico|ireland|australia|"
    r"poland|romania|brazil|singapore)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class PostingView:
    """What the gate reads from one raw posting. Built once, from rules only."""

    fingerprint: str
    # When the posting appeared: the posting date, else when the source fetched it.
    seen_at: datetime
    location_text: str | None
    end_client: str | None
    skills: frozenset[str]
    c2c_allowed: bool | None
    third_party_ok: bool | None
    work_auth_allowed: frozenset[str]
    work_auth_blocked: frozenset[str]
    tax_terms: frozenset[str]
    city: str | None
    state: str | None
    # What a vendor duplicate attaches to (the extractor's reading of the posting).
    vendor_company: str | None
    vendor_domain: str | None
    contact_email: str | None
    contact_name: str | None


@dataclass(frozen=True, slots=True)
class BenchConsultant:
    """A marketed consultant as the gate sees them: the fit terms and their skill keys."""

    terms: ConsultantTerms
    skills: frozenset[str]


def _norm(value: str | None) -> str:
    text = re.sub(r"[^a-z0-9 ]+", " ", (value or "").lower())
    return " ".join(text.split())


def fingerprint(
    *,
    title: str | None,
    end_client: str | None,
    city: str | None,
    state: str | None,
    skill_keys: Collection[str],
) -> str:
    """The duplicate key: normalized title, end client, city/state and sorted skills."""
    parts = [
        _norm(title),
        _norm(end_client),
        _norm(city),
        (state or "").strip().upper(),
        ",".join(sorted(skill_keys)),
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def view_of(raw: RawPosting, adapter: AdapterKind) -> PostingView:
    """Read one raw posting with the intake's own readers (pure)."""
    posting = posting_in(raw, adapter)
    text = posting.text
    details = extract.details(
        text,
        sender_email=posting.sender_email,
        sender_name=posting.sender_name,
        company=posting.company,
        given_url=posting.posting_url,
    )
    result = classifier.classify(text)
    city, state = normalize.split_location(posting.location_text)
    if city is None and state is None:
        city, state = extract.posting_location(text)
    title = normalize.clean_text(posting.title, 200) or extract.posting_title(text)
    found = frozenset(skills.mentioned(text))
    return PostingView(
        fingerprint=fingerprint(
            title=title,
            end_client=details.end_client,
            city=city,
            state=state,
            skill_keys=found,
        ),
        seen_at=posting.posted_at or raw.fetched_at,
        location_text=posting.location_text,
        end_client=details.end_client,
        skills=found,
        c2c_allowed=result.c2c_allowed,
        third_party_ok=result.third_party_ok,
        work_auth_allowed=frozenset(result.work_auth_allowed),
        work_auth_blocked=frozenset(result.work_auth_blocked),
        tax_terms=frozenset(result.tax_terms),
        city=city,
        state=state,
        vendor_company=details.vendor_company,
        vendor_domain=details.vendor_domain,
        contact_email=details.contact_email,
        contact_name=details.contact_name,
    )


def skill_keys(values: Collection[str] | None) -> frozenset[str]:
    """A consultant's skill list as the canonical keys the posting's skills use."""
    return frozenset(skills.canonical(value) for value in values or [] if value)


def _is_non_us(location_text: str | None) -> bool:
    return bool(location_text and _NON_US.search(location_text))


def _overlap_met(view: PostingView, consultant: BenchConsultant, pct: int) -> bool:
    if not view.skills:
        return True  # nothing extracted to compare: the rules can't rule this consultant out
    shared = len(view.skills & consultant.skills)
    return shared * 100 >= pct * len(view.skills)


def _bench_reason(
    view: PostingView, consultants: list[BenchConsultant], *, now: datetime, overlap_pct: int
) -> str | None:
    if not consultants:
        return REASON_EMPTY_BENCH
    requirement = RequirementTerms(
        kind=EXTERNAL_REQUIREMENT,
        status=JobStatus.ACTIVE,
        visa_allowed=view.work_auth_allowed,
        visa_blocked=view.work_auth_blocked,
        tax_terms=view.tax_terms,
        c2c_allowed=view.c2c_allowed,
        third_party_ok=view.third_party_ok,
        pay_ceiling=None,
        bill_rate=None,
        rate_unit=None,
        remote_type=None,
        city=view.city,
        state=view.state,
        country=None,
        expires_at=None,
    )
    for consultant in consultants:
        if not _overlap_met(view, consultant, overlap_pct):
            continue
        if fit.evaluate(consultant.terms, requirement, now=now).blocked_by is None:
            return None
    return REASON_NO_BENCH_FIT


def decide(
    view: PostingView,
    *,
    now: datetime,
    max_age_hours: int,
    overlap_pct: int,
    consultants: list[BenchConsultant],
    known_fingerprints: Mapping[str, Any],
) -> str | None:
    """The first failing step's reason, or None when the posting passes every step.

    `known_fingerprints` holds the fingerprints of open requirements and of postings already
    passed in this batch. A match makes the posting a duplicate of them.
    """
    if now - view.seen_at > timedelta(hours=max_age_hours):
        return REASON_STALE
    if _is_non_us(view.location_text):
        return REASON_NOT_US
    if view.c2c_allowed is False:
        return REASON_W2_ONLY
    if view.third_party_ok is False:
        return REASON_NO_THIRD_PARTY
    if view.fingerprint in known_fingerprints:
        return REASON_DUPLICATE
    return _bench_reason(view, consultants, now=now, overlap_pct=overlap_pct)
