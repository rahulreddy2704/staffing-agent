"""The client-ready resume in a submittal pack (C6).

BS4's approved tailored resume for this job when there is one (already traced line by line),
else the base resume reordered for the job with its wording unchanged (BS4's rules mode). It is
only ever reformatted: nothing is added. The candidate's contact details are stripped from
every line, because the agency owns the relationship: emails, phone numbers, links (LinkedIn,
GitHub, portfolios, bare personal domains, @handles), ZIP codes, personal details (address,
date of birth, marital status, nationality) and the labels they leave behind ("Phone:").
"""

import copy
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.preparation.checks import base_resume
from app.modules.preparation.models import TailoringStatus
from app.modules.preparation.sections import BaseResume, read_base_resume
from app.modules.preparation.service import latest_tailored
from app.modules.preparation.tailoring import JobFocus, tailor

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SOCIAL = (
    "linkedin|github|gitlab|twitter|x|medium|behance|dribbble|stackoverflow|facebook|instagram"
)
_URL = re.compile(rf"(?:https?://|www\.)\S+|\b(?:[\w-]+\.)*(?:{_SOCIAL})\.com\S*", re.IGNORECASE)
# A bare personal domain ("ravikumar.dev", "jane-doe.me/work"). Lower case only, so "ASP.NET"
# and "Node.js" stay.
_DOMAIN = re.compile(
    r"(?<![\w.@/-])[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*"
    r"\.(?:com|net|org|io|dev|me|co|in|ai|app|info|page|site|tech|xyz|blog)\b(?:/\S*)?"
)
_HANDLE = re.compile(r"(?<![\w.])@[A-Za-z0-9_.]{2,}")
# Personal details: the label and its value, up to the next separator.
_PERSONAL = re.compile(
    r"\b(?:(?:current |permanent |home |mailing )?address|date of birth|birth ?date"
    r"|d\.?o\.?b\.?|marital status|nationality|gender|sex|religion|passport(?: no\.?| number)?"
    r"|father'?s name|mother'?s name|spouse)\s*[:\-–]\s*[^|•·;]*",
    re.IGNORECASE,
)
# A ZIP code after a state ("TX 75201-1234"): the state stays, the ZIP goes.
_ZIP = re.compile(r"\b([A-Z]{2}),?\s+\d{5}(?:-\d{4})?\b")
# A run of digits and phone punctuation; it's a phone number when it has 10 to 15 digits
# (so "2019 - 2021" and "1,000,000" are left alone). A longer run is searched for US numbers.
_PHONE_RUN = re.compile(r"\+?\(?\d[\d\s().-]{8,}\d")
_US_PHONE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
_LABEL = re.compile(
    r"\b(?:e-?mail|phone|mobile|cell|tel|contact|linkedin|github|website|portfolio)\s*:\s*"
    r"(?=$|[|,;·•])",
    re.IGNORECASE,
)
_LEFTOVER = re.compile(r"(?:\s*[|,;·•]\s*){2,}")
# Keys whose values are ids, not text.
_NOT_TEXT = frozenset({"id", "sources", "base_resume_id", "origin"})


@dataclass(frozen=True)
class ResumeContent:
    content: dict[str, Any]
    # "tailored" (BS4's approved resume) or "base" (reordered only).
    source: str
    base: BaseResume


def _phone(match: re.Match[str]) -> str:
    run = match.group(0)
    digits = sum(char.isdigit() for char in run)
    return "" if 10 <= digits <= 15 else _US_PHONE.sub("", run)


def strip_contact_text(text: str, known: tuple[str, ...] = ()) -> str:
    """The line without contact details, links, personal details or the candidate's handles."""
    for value in known:
        text = re.sub(re.escape(value), "", text, flags=re.IGNORECASE)
    text = _EMAIL.sub("", text)
    text = _URL.sub("", text)
    text = _DOMAIN.sub("", text)
    text = _HANDLE.sub("", text)
    text = _PERSONAL.sub("", text)
    text = _ZIP.sub(r"\1", text)
    text = _PHONE_RUN.sub(_phone, text)
    text = _LABEL.sub("", text)
    text = _LEFTOVER.sub(" | ", text)
    return " ".join(text.split()).strip(" |,;·•")


def _strip(value: Any, known: tuple[str, ...]) -> Any:
    if isinstance(value, str):
        return strip_contact_text(value, known)
    if isinstance(value, list):
        items = [_strip(item, known) for item in value]
        # A bullet that was nothing but contact details goes.
        return [
            item
            for item in items
            if item != "" and not (isinstance(item, dict) and item.get("text") == "")
        ]
    if isinstance(value, dict):
        return {
            key: item if key in _NOT_TEXT else _strip(item, known) for key, item in value.items()
        }
    return value


def known_contacts(candidate: Candidate) -> tuple[str, ...]:
    values = [*(candidate.emails or []), *(candidate.phones or [])]
    if candidate.linkedin_url:
        values.append(candidate.linkedin_url)
    return tuple(value for value in values if value and len(value) >= 6)


def strip_contacts(content: dict[str, Any], known: tuple[str, ...] = ()) -> dict[str, Any]:
    return _strip(copy.deepcopy(content), known)


def resume_content(db: Session, candidate: Candidate, job: JobOrder) -> ResumeContent:
    resume = base_resume(db, candidate.id)
    if resume is None:
        raise DomainError("This candidate has no parsed resume. Upload one first.")
    base = read_base_resume(candidate, resume)
    tailored = latest_tailored(db, candidate.id, job.id)
    if tailored is not None and tailored.status is TailoringStatus.APPROVED:
        content, source = tailored.content, "tailored"
    else:
        content, source = tailor(base, JobFocus.from_job(job), use_ai=False).content, "base"
    return ResumeContent(strip_contacts(content, known_contacts(candidate)), source, base)
