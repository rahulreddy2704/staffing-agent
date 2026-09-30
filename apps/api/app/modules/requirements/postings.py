"""A BS1 raw posting as a requirement's intake: the text the classifier reads, and what the
source knows (sender, company, link, easy apply). Pure functions.

- A vendor email keeps its subject line on top ("Subject: ..."), because vendors put the tax
  terms and visas there, and the body outranks it where they disagree.
- A job-board posting gets the board's structured fields as labelled lines ahead of the
  description. Dice's "Third Party" employment type is its corp-to-corp flag (ADR 008), so it
  reads as "Employment Type: C2C (Dice: Third Party)". Nothing else is added or reworded.
"""

from typing import Any

from app.modules.jobs.models import JobSource
from app.modules.requirements.service import PostingIn
from app.modules.sources.models import AdapterKind, RawPosting

# Dice's employment types, as the classifier reads them.
_DICE_EMPLOYMENT = {
    "THIRD_PARTY": "C2C (Dice: Third Party)",
    "CONTRACTS": "Contract",
    "FULLTIME": "Full time position",
    "PARTTIME": "Part time",
}


def job_source(adapter: AdapterKind) -> JobSource:
    return JobSource.INBOX if adapter is AdapterKind.EMAIL_INBOX else JobSource.BOARD


def _employment(adapter: AdapterKind, raw: dict[str, Any]) -> str | None:
    if adapter is AdapterKind.DICE:
        value = raw.get("employment_type")
        if isinstance(value, list):
            return ", ".join(_DICE_EMPLOYMENT.get(str(v), str(v)) for v in value) or None
        return _DICE_EMPLOYMENT.get(str(value), str(value)) if value else None
    statuses = raw.get("employment_statuses")
    if isinstance(statuses, list) and statuses:
        return ", ".join(str(status).replace("_", " ") for status in statuses)
    return None


def _remote(adapter: AdapterKind, raw: dict[str, Any]) -> str | None:
    if raw.get("hybrid") is True:
        return "hybrid"
    if raw.get("is_remote") is True or raw.get("remote") is True:
        return "remote"
    return None


def posting_in(raw: RawPosting, adapter: AdapterKind) -> PostingIn:
    fields = raw.raw or {}
    if adapter is AdapterKind.EMAIL_INBOX:
        subject = fields.get("subject")
        text = f"Subject: {subject}\n\n{raw.body}" if subject else raw.body
        return PostingIn(
            text=text,
            title=raw.title,
            location_text=raw.location_text,
            posted_at=raw.posted_at,
            sender_email=raw.sender_email,
            sender_name=raw.sender_name,
            external_id=raw.external_id,
        )
    lines = [
        f"Job Title: {raw.title}" if raw.title else None,
        f"Company: {raw.company}" if raw.company else None,
        f"Location: {raw.location_text}" if raw.location_text else None,
    ]
    employment = _employment(adapter, fields)
    if employment:
        lines.append(f"Employment Type: {employment}")
    header = "\n".join(line for line in lines if line)
    return PostingIn(
        text=f"{header}\n\n{raw.body}" if header else raw.body,
        title=raw.title,
        company=raw.company,
        location_text=raw.location_text,
        posting_url=raw.url,
        posted_at=raw.posted_at,
        external_id=raw.external_id,
        easy_apply=fields.get("easy_apply") is True,
        remote=_remote(adapter, fields),
    )
