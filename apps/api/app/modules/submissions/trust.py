"""The trust trail: what each submission's send recorded, read back from the audit log.

mark_applied() writes the source, the verification result and the duplicate check into the
`submission.applied` event when the profile goes out, so the trail shows what was true then,
not what the requirement says now. Sends from before that change have no such fields; the
trail says "not recorded" for them instead of guessing.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.events import service as events
from app.modules.jobs.models import JobOrder
from app.modules.sources.models import Source
from app.modules.submissions.models import Submission
from app.modules.submissions.schemas import TrustEventOut, TrustOut

PASTED = "Pasted by recruiter"
# Event metadata the trail shows. Everything else stays in the audit log only.
_SHOWN = ("via", "method", "source", "verification", "duplicate_check")


def source_label(db: Session, job: JobOrder) -> str:
    """Where the requirement came from: its BS1 source's name, or pasted by the recruiter."""
    if job.source_id is None:
        return PASTED
    source = db.get(Source, job.source_id)
    return source.name if source is not None else PASTED


def _detail(action: str, meta: dict[str, Any]) -> dict[str, Any]:
    detail = {key: meta[key] for key in _SHOWN if meta.get(key) is not None}
    if action == "submission.email_sent" and meta.get("to"):
        detail["recipient"] = meta["to"]
    return detail


def build(db: Session, submission: Submission) -> TrustOut:
    """The trail for one submission. Newest events last, as the story reads."""
    rows = events.list_activities(
        db, is_admin=True, entity_type="submission", entity_id=submission.id, limit=100
    )
    rows.reverse()
    sent = next((row for row in reversed(rows) if row[0].action == "submission.applied"), None)
    sent_meta: dict[str, Any] = sent[0].meta if sent is not None else {}

    if submission.applied_at is None:
        job = db.get(JobOrder, submission.job_id)
        source = source_label(db, job) if job is not None else None
    else:
        source = sent_meta.get("source")

    return TrustOut(
        submission_id=submission.id,
        sent=submission.applied_at is not None,
        sent_at=submission.applied_at,
        sent_by=(sent[1] or "System") if sent is not None else None,
        via=submission.applied_via,
        source=source,
        verification=sent_meta.get("verification"),
        duplicate_check=sent_meta.get("duplicate_check"),
        events=[
            TrustEventOut(
                action=activity.action,
                occurred_at=activity.occurred_at,
                actor=name or "System",
                detail=_detail(activity.action, activity.meta),
            )
            for activity, name in rows
        ],
    )
