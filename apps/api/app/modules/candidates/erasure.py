"""Data-subject requests: export, delete or anonymise one candidate (owners and admins).

Delete removes the candidate and everything hanging off them: resumes and their stored files,
the embedding, matches, hotlist entries, tailored resumes and checks, unsent submissions and
their packs, outreach threads and messages, and screens. It refuses once a submission went out
to a client or vendor: that record belongs to the agency too, so anonymise instead.

Kept on purpose: contact_suppressions rows (the address must stay blocked to honor STOP and
unsubscribes; their message link is cleared), activity rows (ids only, no PII), and CSV
import files (one file holds many people; delete the import's file separately if needed).
"""

import logging
import uuid
from typing import Any

from sqlalchemy import delete, inspect, or_, select, text, update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import (
    Candidate,
    CandidateEmbedding,
    CandidateResume,
    CandidateStatus,
)
from app.modules.hotlists.models import HotlistItem, HotlistRun
from app.modules.integrations.file_storage import StorageError, get_file_storage
from app.modules.matching.models import Match
from app.modules.outreach.models import ContactSuppression, OutreachMessage, OutreachThread
from app.modules.preparation.models import RtrConfirmation, TailoredResume, Verification
from app.modules.prescreen.models import Prescreen, PrescreenTurn
from app.modules.submissions.models import Submission, SubmissionEmail, SubmissionStatus
from app.modules.submittals.models import SubmittalPack

logger = logging.getLogger(__name__)

UNSENT = (SubmissionStatus.READY, SubmissionStatus.PENDING_APPROVAL)
ANONYMISED_NAME = "Anonymised candidate"
# Never exported: link secrets, internal keys and derived search columns.
_NOT_EXPORTED = {
    "agency_id",
    "search_vector",
    "skill_keys",
    "name_key",
    "raw_text",
    "file_key",
    "token",
    "public_token",
    "reply_token",
}


def _locked(db: Session, candidate_id: uuid.UUID) -> Candidate:
    candidate = db.scalar(select(Candidate).where(Candidate.id == candidate_id).with_for_update())
    if candidate is None:
        raise NotFoundError("Candidate not found.")
    return candidate


def _row(obj: Any) -> dict[str, Any]:
    return {
        attr.key: getattr(obj, attr.key)
        for attr in inspect(type(obj)).column_attrs
        if attr.key not in _NOT_EXPORTED
    }


def _rows(db: Session, model: Any, *where: Any) -> list[dict[str, Any]]:
    return [_row(obj) for obj in db.scalars(select(model).where(*where))]


def export(tenant: TenantContext, candidate_id: uuid.UUID) -> dict[str, Any]:
    """Everything stored about the candidate, as one JSON-able document."""
    db = tenant.db
    candidate = _locked(db, candidate_id)
    screens = _rows(db, Prescreen, Prescreen.candidate_id == candidate.id)
    for screen in screens:
        screen["turns"] = _rows(db, PrescreenTurn, PrescreenTurn.prescreen_id == screen["id"])
    document = {
        "profile": _row(candidate),
        "resumes": _rows(db, CandidateResume, CandidateResume.candidate_id == candidate.id),
        "messages": _rows(db, OutreachMessage, OutreachMessage.candidate_id == candidate.id),
        "matches": _rows(db, Match, Match.candidate_id == candidate.id),
        "screens": screens,
        "submissions": _rows(db, Submission, Submission.candidate_id == candidate.id),
    }
    log_activity(
        db,
        actor=tenant.actor,
        action="candidate.exported",
        entity_type="candidate",
        entity_id=candidate.id,
    )
    db.commit()
    return document


def delete_candidate(tenant: TenantContext, candidate_id: uuid.UUID) -> None:
    db = tenant.db
    candidate = _locked(db, candidate_id)
    cid = candidate.id
    sent = db.scalar(
        select(Submission.id)
        .where(Submission.candidate_id == cid, Submission.status.not_in(UNSENT))
        .limit(1)
    )
    if sent is not None:
        raise ConflictError(
            "This candidate was submitted to a client, and that record must stay. "
            "Anonymise the candidate instead."
        )

    threads = select(OutreachThread.id).where(OutreachThread.candidate_id == cid)
    messages = select(OutreachMessage.id).where(
        or_(OutreachMessage.candidate_id == cid, OutreachMessage.thread_id.in_(threads))
    )
    screens = select(Prescreen.id).where(Prescreen.candidate_id == cid)
    submissions = select(Submission.id).where(Submission.candidate_id == cid)
    runs = select(HotlistRun.id).where(HotlistRun.candidate_id == cid)
    file_keys = list(
        db.scalars(select(CandidateResume.file_key).where(CandidateResume.candidate_id == cid))
    )
    message_ids = list(db.scalars(messages))

    db.execute(delete(PrescreenTurn).where(PrescreenTurn.prescreen_id.in_(screens)))
    db.execute(delete(Prescreen).where(Prescreen.candidate_id == cid))
    # The block stays (STOP must be honored); only its link to the deleted message goes.
    db.execute(
        update(ContactSuppression)
        .where(ContactSuppression.message_id.in_(message_ids))
        .values(message_id=None)
    )
    db.execute(delete(OutreachMessage).where(OutreachMessage.id.in_(message_ids)))
    db.execute(delete(OutreachThread).where(OutreachThread.candidate_id == cid))
    db.execute(delete(SubmittalPack).where(SubmittalPack.submission_id.in_(submissions)))
    db.execute(delete(SubmissionEmail).where(SubmissionEmail.submission_id.in_(submissions)))
    db.execute(delete(Submission).where(Submission.candidate_id == cid))
    for model in (RtrConfirmation, Verification, TailoredResume, Match):
        db.execute(delete(model).where(model.candidate_id == cid))
    db.execute(
        delete(HotlistItem).where(
            or_(HotlistItem.candidate_id == cid, HotlistItem.run_id.in_(runs))
        )
    )
    db.execute(delete(HotlistRun).where(HotlistRun.candidate_id == cid))
    db.execute(delete(CandidateEmbedding).where(CandidateEmbedding.candidate_id == cid))
    db.execute(delete(CandidateResume).where(CandidateResume.candidate_id == cid))
    db.delete(candidate)
    log_activity(
        db,
        actor=tenant.actor,
        action="candidate.deleted",
        entity_type="candidate",
        entity_id=cid,
        metadata={"resumes": len(file_keys), "messages": len(message_ids)},
    )
    db.commit()
    _delete_files(file_keys)


def anonymise(tenant: TenantContext, candidate_id: uuid.UUID) -> None:
    anonymise_candidate(tenant.db, candidate_id, tenant.actor)


def anonymise_candidate(db: Session, candidate_id: uuid.UUID, actor: Actor) -> None:
    """Blank who the candidate is but keep the row, so submissions, tailored resumes and
    messages already sent stay on the agency's record. Resume files and text are removed, and
    the candidate's earlier activity rows lose their metadata (the rows stay as the audit trail).
    `actor` is the user, or Actor.system() for the retention sweep."""
    candidate = _locked(db, candidate_id)
    blanked = {
        "full_name": ANONYMISED_NAME,
        "name_key": "",
        "emails": [],
        "phones": [],
        "linkedin_url": None,
        "title": None,
        "summary": None,
        "city": None,
        "state": None,
        "country": None,
        "skills": [],
        "availability": None,
        "source_detail": None,
        "work_authorization": None,
        "visa_expiry": None,
        "preferred_locations": [],
        "status": CandidateStatus.DO_NOT_USE,
        "sms_opt_in": False,
        "email_opt_out": True,
    }
    for name, value in blanked.items():
        setattr(candidate, name, value)
    # Later imports and parses must not fill the fields back in.
    candidate.edited_fields = sorted(set(candidate.edited_fields or []) | set(blanked))
    resumes = list(
        db.scalars(select(CandidateResume).where(CandidateResume.candidate_id == candidate.id))
    )
    for resume in resumes:
        resume.raw_text = None
        resume.parsed_json = None
        resume.filename = "removed"
    db.execute(delete(CandidateEmbedding).where(CandidateEmbedding.candidate_id == candidate.id))
    # The app role can't update activity rows; this function clears only this candidate's metadata.
    db.execute(
        text("SELECT strip_candidate_activity_meta(:agency, :candidate)"),
        {"agency": candidate.agency_id, "candidate": candidate.id},
    )
    log_activity(
        db,
        actor=actor,
        action="candidate.anonymised",
        entity_type="candidate",
        entity_id=candidate.id,
        metadata={"resumes": len(resumes)},
    )
    db.commit()
    _delete_files([resume.file_key for resume in resumes])


def _delete_files(keys: list[str]) -> None:
    storage = get_file_storage()
    for key in keys:
        try:
            storage.delete(key)
        except (StorageError, OSError):
            # The rows are gone; an orphaned file can be removed from the bucket by hand.
            logger.warning("couldn't delete stored file %s", key)
