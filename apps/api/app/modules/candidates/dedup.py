"""Duplicate detection and merging.

Match order: shared email, shared phone, same LinkedIn profile, then a fuzzy name match. A
fuzzy match needs the same surname, a compatible first name (Jon/Jonathan, accents, initials)
AND a corroborating signal: the same city and state, or a shared employer. A name alone never
merges two people.

Callers hold lock_candidates() for the whole find-then-create transaction, so two uploads of
the same person (even in one batch, on two workers) can't both create a candidate.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.modules.candidates import normalize, parsing
from app.modules.candidates.models import (
    Candidate,
    CandidateResume,
    CandidateStatus,
    MatchReason,
    ResumeStatus,
)

FUZZY_POOL_LIMIT = 200
FIRST_NAME_SIMILARITY = 0.85
NICKNAMES = {
    frozenset(pair)
    for pair in [
        ("bob", "robert"), ("rob", "robert"), ("bill", "william"), ("will", "william"),
        ("liz", "elizabeth"), ("beth", "elizabeth"), ("jim", "james"), ("jimmy", "james"),
        ("kate", "katherine"), ("katie", "katherine"), ("kathy", "katherine"),
        ("tony", "anthony"), ("dick", "richard"), ("rick", "richard"), ("peggy", "margaret"),
        ("maggie", "margaret"), ("chuck", "charles"), ("charlie", "charles"), ("ted", "edward"),
        ("ed", "edward"), ("sue", "susan"), ("jack", "john"), ("hank", "henry"),
        ("dave", "david"), ("mike", "michael"), ("steve", "steven"), ("steve", "stephen"),
        ("joe", "joseph"), ("tom", "thomas"), ("alex", "alexander"), ("sam", "samantha"),
        ("sam", "samuel"), ("jen", "jennifer"), ("jenny", "jennifer"), ("becky", "rebecca"),
    ]
}  # fmt: skip

# Candidate fields a resume or CSV row can supply. Lists are merged separately.
SCALAR_FIELDS = (
    "full_name",
    "linkedin_url",
    "title",
    "summary",
    "city",
    "state",
    "country",
    "work_authorization",
    "years_experience",
    "availability",
    "source_detail",
    "relocation_ok",
    "remote_only",
)
LIST_FIELDS = ("emails", "phones", "skills", "preferred_locations")
# Unioned ignoring case ("Python" and "python" are one skill).
CASEFOLD_LISTS = frozenset({"skills", "preferred_locations"})


@dataclass
class Identity:
    """What an incoming resume or row says about who the person is."""

    full_name: str
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    linkedin_url: str | None = None
    city: str | None = None
    state: str | None = None
    employers: set[str] = field(default_factory=set)

    @property
    def name_key(self) -> str:
        return normalize.name_key(self.full_name)


def lock_candidates(db: Session, agency_id: uuid.UUID) -> None:
    """Serialize candidate creation within one agency until the transaction ends."""
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"candidates:{agency_id}"},
    )


def find_duplicate(db: Session, identity: Identity) -> tuple[Candidate, MatchReason] | None:
    oldest_first = (Candidate.created_at, Candidate.id)
    if identity.emails:
        match = db.scalar(
            select(Candidate)
            .where(Candidate.emails.overlap(identity.emails))
            .order_by(*oldest_first)
        )
        if match:
            return match, MatchReason.EMAIL
    if identity.phones:
        match = db.scalar(
            select(Candidate)
            .where(Candidate.phones.overlap(identity.phones))
            .order_by(*oldest_first)
        )
        if match:
            return match, MatchReason.PHONE
    if identity.linkedin_url:
        match = db.scalar(
            select(Candidate)
            .where(Candidate.linkedin_url == identity.linkedin_url)
            .order_by(*oldest_first)
        )
        if match:
            return match, MatchReason.LINKEDIN
    match = _fuzzy_name_match(db, identity)
    return (match, MatchReason.NAME) if match else None


def _fuzzy_name_match(db: Session, identity: Identity) -> Candidate | None:
    tokens = identity.name_key.split()
    if len(tokens) < 2:
        return None  # a single name is too weak to match on
    surname = tokens[0]
    pool = db.scalars(
        select(Candidate)
        .where(
            or_(
                Candidate.name_key == surname,
                Candidate.name_key.startswith(f"{surname} ", autoescape=True),
            )
        )
        .order_by(Candidate.created_at, Candidate.id)
        .limit(FUZZY_POOL_LIMIT)
    )
    for candidate in pool:
        if first_names_match(tokens[1], candidate.name_key.split()[1:2]) and _corroborated(
            db, identity, candidate
        ):
            return candidate
    return None


def first_names_match(first: str, others: list[str]) -> bool:
    if not others:
        return False
    other = others[0]
    if first == other or frozenset((first, other)) in NICKNAMES:
        return True
    shorter, longer = sorted((first, other), key=len)
    if len(shorter) >= 3 and longer.startswith(shorter):
        return True  # Jon / Jonathan, Chris / Christopher
    return SequenceMatcher(None, first, other).ratio() >= FIRST_NAME_SIMILARITY


def _same(a: str | None, b: str | None) -> bool:
    return bool(a and b and a.strip().lower() == b.strip().lower())


def _corroborated(db: Session, identity: Identity, candidate: Candidate) -> bool:
    if _same(identity.city, candidate.city) and (
        _same(identity.state, candidate.state) or not (identity.state and candidate.state)
    ):
        return True
    if not identity.employers:
        return False
    latest = db.scalar(
        select(CandidateResume.parsed_json)
        .where(
            CandidateResume.candidate_id == candidate.id,
            CandidateResume.status == ResumeStatus.PARSED,
        )
        .order_by(CandidateResume.version.desc())
        .limit(1)
    )
    return bool(identity.employers & parsing.employer_keys(latest))


# --- Creating and merging --------------------------------------------------------------------


def apply_new(candidate: Candidate, fields: dict[str, Any]) -> None:
    """Fill a brand-new candidate from normalized fields."""
    for name, value in fields.items():
        if value is not None:
            setattr(candidate, name, value)
    candidate.name_key = normalize.name_key(candidate.full_name)


def _union(current: list[str], incoming: list[str], *, casefold: bool) -> list[str]:
    seen = {value.lower() if casefold else value for value in current}
    merged = list(current)
    for value in incoming:
        key = value.lower() if casefold else value
        if key not in seen:
            seen.add(key)
            merged.append(value)
    return merged


def merge(candidate: Candidate, fields: dict[str, Any], *, overwrite: bool) -> list[str]:
    """Merge incoming normalized fields into an existing candidate; returns the changed fields.

    overwrite=True (a newer resume): its values replace older ones. overwrite=False (a CSV
    row): it only fills blanks. Either way fields a recruiter edited are left alone, and
    emails, phones and skills are unioned.
    """
    locked = set(candidate.edited_fields or [])
    changed: list[str] = []
    for name in LIST_FIELDS:
        incoming = fields.get(name) or []
        if name in locked or not incoming:
            continue
        merged = _union(getattr(candidate, name) or [], incoming, casefold=name in CASEFOLD_LISTS)
        if merged != (getattr(candidate, name) or []):
            setattr(candidate, name, merged)
            changed.append(name)
    for name in SCALAR_FIELDS:
        value = fields.get(name)
        if value is None or value == "" or name in locked:
            continue
        current = getattr(candidate, name)
        if current == value or (current not in (None, "") and not overwrite):
            continue
        setattr(candidate, name, value)
        changed.append(name)
    # The rate is one value with a unit (a CHECK keeps them together).
    rate, unit = fields.get("rate_expectation"), fields.get("rate_unit")
    if (
        rate is not None
        and unit is not None
        and "rate_expectation" not in locked
        and (candidate.rate_expectation is None or overwrite)
        and (candidate.rate_expectation, candidate.rate_unit) != (rate, unit)
    ):
        candidate.rate_expectation, candidate.rate_unit = rate, unit
        changed.append("rate_expectation")
    if "full_name" in changed:
        candidate.name_key = normalize.name_key(candidate.full_name)
    return changed


def merge_safety_fields(candidate: Candidate, fields: dict[str, Any]) -> list[str]:
    """Fields where the cautious value always wins, whoever edited them.

    - email_opt_out can be switched on by any source, never off (CAN-SPAM).
    - do_not_use status from an agency's ATS is always kept.
    - last_contacted_at takes the later date.
    SMS consent is never granted by a merge (TCPA); see imports.py.
    """
    changed = []
    if fields.get("email_opt_out") is True and not candidate.email_opt_out:
        candidate.email_opt_out = True
        changed.append("email_opt_out")
    if (
        fields.get("status") is CandidateStatus.DO_NOT_USE
        and candidate.status is not CandidateStatus.DO_NOT_USE
    ):
        candidate.status = CandidateStatus.DO_NOT_USE
        changed.append("status")
    contacted: datetime | None = fields.get("last_contacted_at")
    if contacted and (
        candidate.last_contacted_at is None or contacted > candidate.last_contacted_at
    ):
        candidate.last_contacted_at = contacted
        changed.append("last_contacted_at")
    return changed
