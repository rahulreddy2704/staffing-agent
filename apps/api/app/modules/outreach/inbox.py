"""The Inbox and other reads of conversations: thread lists, one conversation, a job's
Outreach tab, a candidate's threads, read marks and label corrections."""

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.matching.models import Match
from app.modules.nudges.timeline import labels as nudge_labels
from app.modules.outreach import compliance, inbound, sending
from app.modules.outreach.models import (
    Channel,
    Direction,
    MessageKind,
    OutreachMessage,
    OutreachThread,
    ReplyLabel,
)
from app.modules.outreach.schemas import (
    JobOutreachRow,
    JobRef,
    MessageOut,
    PersonRef,
    ThreadCounts,
    ThreadDetailOut,
    ThreadListOut,
    ThreadOut,
)


def _now() -> datetime:
    return datetime.now(UTC)


THREAD_VIEWS = ("all", "needs_reply", "interested", "unread", "unknown")


MAX_THREAD_MESSAGES = 200


def _people(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, PersonRef]:
    if not ids:
        return {}
    rows = db.execute(select(Candidate.id, Candidate.full_name).where(Candidate.id.in_(ids)))
    return {cid: PersonRef(id=cid, full_name=name) for cid, name in rows}


def _jobs(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, JobRef]:
    if not ids:
        return {}
    rows = db.execute(select(JobOrder.id, JobOrder.title).where(JobOrder.id.in_(ids)))
    return {jid: JobRef(id=jid, title=title) for jid, title in rows}


def _threads_out(db: Session, threads: list[OutreachThread]) -> list[ThreadOut]:
    ids = [t.id for t in threads]
    last: dict[uuid.UUID, OutreachMessage] = {}
    if ids:
        newest = (
            select(OutreachMessage.thread_id, func.max(OutreachMessage.created_at).label("at"))
            .where(OutreachMessage.thread_id.in_(ids))
            .group_by(OutreachMessage.thread_id)
            .subquery()
        )
        for message in db.scalars(
            select(OutreachMessage).join(
                newest,
                (OutreachMessage.thread_id == newest.c.thread_id)
                & (OutreachMessage.created_at == newest.c.at),
            )
        ):
            last[message.thread_id] = message
    job_ids: set[uuid.UUID] = {m.job_id for m in last.values() if m.job_id}
    people = _people(db, {t.candidate_id for t in threads if t.candidate_id})
    jobs = _jobs(db, job_ids)
    items = []
    for thread in threads:
        message = last.get(thread.id)
        items.append(
            ThreadOut(
                id=thread.id,
                channel=thread.channel,
                address=thread.address,
                candidate=people.get(thread.candidate_id) if thread.candidate_id else None,
                job=jobs.get(message.job_id) if message and message.job_id else None,
                last_message_at=thread.last_message_at,
                unread_count=thread.unread_count,
                needs_reply=thread.needs_reply,
                last_label=thread.last_label,
                preview=message.body[:160] if message else None,
                last_direction=message.direction if message else None,
            )
        )
    return items


def list_threads(
    tenant: TenantContext, *, view: str, channel: Channel | None, limit: int, offset: int
) -> ThreadListOut:
    db = tenant.db
    base = select(OutreachThread).where(OutreachThread.last_message_at.is_not(None))
    if channel is not None:
        base = base.where(OutreachThread.channel == channel)
    filters = {
        "needs_reply": OutreachThread.needs_reply,
        "interested": OutreachThread.last_label == ReplyLabel.INTERESTED,
        "unread": OutreachThread.unread_count > 0,
        "unknown": OutreachThread.candidate_id.is_(None),
    }
    stmt = base.where(filters[view]) if view in filters else base

    def count(where: object = None) -> int:
        query = base if where is None else base.where(where)  # type: ignore[arg-type]
        return db.scalar(select(func.count()).select_from(query.subquery())) or 0

    counts = ThreadCounts(
        all=count(),
        needs_reply=count(filters["needs_reply"]),
        interested=count(filters["interested"]),
        unread=count(filters["unread"]),
    )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    threads = list(
        db.scalars(
            stmt.order_by(OutreachThread.last_message_at.desc(), OutreachThread.id)
            .limit(limit)
            .offset(offset)
        )
    )
    return ThreadListOut(items=_threads_out(db, threads), total=total, counts=counts)


def thread_detail(tenant: TenantContext, thread_id: uuid.UUID) -> ThreadDetailOut:
    db = tenant.db
    thread = db.get(OutreachThread, thread_id)
    if thread is None:
        raise NotFoundError("Conversation not found.")
    messages = list(
        db.scalars(
            select(OutreachMessage)
            .where(OutreachMessage.thread_id == thread.id)
            .order_by(OutreachMessage.created_at.desc())
            .limit(MAX_THREAD_MESSAGES)
        )
    )[::-1]
    nudged = nudge_labels(db, [m.id for m in messages])
    ctx = sending.sender(db, tenant.agency_id, tenant.user_id)
    candidate = db.get(Candidate, thread.candidate_id) if thread.candidate_id else None
    kind = (
        MessageKind.REPLY
        if compliance.recently_wrote(db, thread.id, _now())
        else MessageKind.OUTREACH
    )
    verdict = compliance.check(
        db,
        agency=ctx.agency,
        settings=ctx.settings,
        channel=thread.channel,
        address=thread.address,
        candidate=candidate,
        kind=kind,
    )
    opted_out = compliance.active_suppression(db, thread.channel, thread.address) is not None
    return ThreadDetailOut(
        thread=_threads_out(db, [thread])[0],
        messages=[
            MessageOut.model_validate(m).model_copy(update={"nudge": nudged.get(m.id)})
            for m in messages
        ],
        jobs=list(_jobs(db, {m.job_id for m in messages if m.job_id}).values()),
        opted_out=opted_out,
        reply_block=sending.BLOCK_TEXT[verdict.block] if verdict.block else None,
    )


def mark_read(tenant: TenantContext, thread_id: uuid.UUID) -> None:
    db = tenant.db
    thread = db.scalar(
        select(OutreachThread).where(OutreachThread.id == thread_id).with_for_update()
    )
    if thread is None:
        raise NotFoundError("Conversation not found.")
    if thread.unread_count == 0:
        return
    thread.unread_count = 0
    log_activity(
        db,
        actor=tenant.actor,
        action="outreach_thread.read",
        entity_type="outreach_thread",
        entity_id=thread.id,
    )
    db.commit()


def set_label(tenant: TenantContext, message_id: uuid.UUID, label: ReplyLabel) -> OutreachMessage:
    db = tenant.db
    message = db.scalar(
        select(OutreachMessage).where(OutreachMessage.id == message_id).with_for_update()
    )
    if message is None:
        raise NotFoundError("Message not found.")
    if message.label is not label:
        inbound.relabel(db, message, label, tenant.user_id)
        db.commit()
    return message


def candidate_threads(tenant: TenantContext, candidate_id: uuid.UUID) -> list[ThreadOut]:
    db = tenant.db
    if db.get(Candidate, candidate_id) is None:
        raise NotFoundError("Candidate not found.")
    threads = list(
        db.scalars(
            select(OutreachThread)
            .where(
                OutreachThread.candidate_id == candidate_id,
                OutreachThread.last_message_at.is_not(None),
            )
            .order_by(OutreachThread.last_message_at.desc())
        )
    )
    return _threads_out(db, threads)


def job_outreach(tenant: TenantContext, job_id: uuid.UUID) -> list[JobOutreachRow]:
    """One row per candidate contacted about the job: the latest message we sent, their
    latest reply's label, and how many replies."""
    db = tenant.db
    if db.get(JobOrder, job_id) is None:
        raise NotFoundError("Job not found.")
    messages = list(
        db.scalars(
            select(OutreachMessage)
            .where(OutreachMessage.job_id == job_id, OutreachMessage.candidate_id.is_not(None))
            .order_by(OutreachMessage.created_at)
        )
    )
    by_candidate: dict[uuid.UUID, list[OutreachMessage]] = defaultdict(list)
    for message in messages:
        assert message.candidate_id is not None
        by_candidate[message.candidate_id].append(message)
    people = _people(db, set(by_candidate))
    match_ids = dict(
        db.execute(
            select(Match.candidate_id, Match.id).where(
                Match.job_id == job_id, Match.candidate_id.in_(by_candidate)
            )
        ).all()
    )
    rows = []
    for candidate_id, items in by_candidate.items():
        sent = [m for m in items if m.direction is Direction.OUTBOUND]
        replies = [m for m in items if m.direction is Direction.INBOUND]
        latest = (sent or items)[-1]
        labelled = [m.label for m in replies if m.label]
        rows.append(
            JobOutreachRow(
                candidate=people[candidate_id],
                match_id=match_ids.get(candidate_id),
                thread_id=latest.thread_id,
                channel=latest.channel,
                status=latest.status,
                block_reason=latest.block_reason,
                label=labelled[-1] if labelled else None,
                last_message_at=items[-1].created_at,
                replies=len(replies),
            )
        )
    return sorted(rows, key=lambda r: r.last_message_at, reverse=True)
