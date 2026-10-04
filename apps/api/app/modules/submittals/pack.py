"""Building a submittal pack, and keeping the approver's edits when it's rebuilt."""

import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.preparation.tailoring import JobFocus
from app.modules.submissions.emails import rate_text, work_auth_label
from app.modules.submissions.models import Submission
from app.modules.submittals import screening, writeup
from app.modules.submittals.content import known_contacts, resume_content
from app.modules.submittals.models import SubmittalPack

FACT_FIELDS = ("rate", "availability", "work_auth")


def facts_for(
    db: Session, candidate: Candidate, job: JobOrder, submission: Submission
) -> tuple[writeup.Facts, Any]:
    """What the write-up is built from, and the resume content."""
    resume = resume_content(db, candidate, job)
    facts = writeup.Facts(
        base=resume.base,
        focus=JobFocus.from_job(job),
        rate=rate_text(submission.rate_submitted, submission.rate_unit),
        availability=candidate.availability,
        work_auth=work_auth_label(candidate.work_authorization),
        screening=screening.of(screening.latest(db, candidate.id, job.id)),
        name_tokens=(candidate.full_name,),
        contacts=known_contacts(candidate),
    )
    return facts, resume


def build(
    db: Session, candidate: Candidate, job: JobOrder, submission: Submission
) -> tuple[SubmittalPack, int, writeup.Facts]:
    """The pack's content, timed (C6 Done-when: under 30 seconds). Not added to the session."""
    started = time.perf_counter()
    facts, resume = facts_for(db, candidate, job, submission)
    built = writeup.build(facts)
    elapsed = int((time.perf_counter() - started) * 1000)
    pack = SubmittalPack(
        resume_content=resume.content,
        resume_source=resume.source,
        writeup=built.content,
        blocked=built.blocked,
        mode=built.mode,
        warning=built.warning,
        prompt_id=built.prompt_id,
        model=built.model,
        generation_ms=elapsed,
        generated_at=datetime.now(UTC),
    )
    return pack, elapsed, facts


def keep_edits(old: SubmittalPack, new: SubmittalPack, facts: writeup.Facts) -> None:
    """A rebuild keeps what the approver edited: their facts, and (when they edited the fit
    lines) their fit list, each line traced again against the current resume; a line that no
    longer traces is moved to `blocked`."""
    content = dict(new.writeup)
    for name in FACT_FIELDS:
        item = (old.writeup or {}).get(name)
        if item and item.get("source") == "recruiter":
            content[name] = item
    old_fit = list((old.writeup or {}).get("fit") or [])
    if any(item.get("origin") == "recruiter" for item in old_fit):
        evidence = writeup.whole(facts)
        # A line read from the data stays only if the data still says it.
        current = {item["text"] for item in writeup.rules_fit(facts, content["skills"])}
        kept, blocked = [], list(new.blocked)
        for item in old_fit:
            if item.get("origin") == "rules":
                reason = None if item["text"] in current else "The data no longer says this."
            else:
                reason = writeup.check_line(facts, item["text"], evidence)
            if reason:
                blocked.append({"text": item["text"], "reason": reason})
            else:
                kept.append(item)
        content["fit"], new.blocked = kept, blocked
    new.writeup = content
