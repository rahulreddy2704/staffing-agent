"""Contact top N: plan (dry run) or queue first messages to a job's best matches, choosing
each candidate's channel from consent. Messages are queued through sending.queue()."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import DomainError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.candidates.models import Candidate
from app.modules.matching.models import Match, MatchStatus
from app.modules.outreach import compliance
from app.modules.outreach.models import (
    BlockReason,
    Channel,
    Direction,
    MessageKind,
    OutreachBatch,
    OutreachMessage,
)
from app.modules.outreach.sending import (
    Sender,
    address_of,
    open_job,
    queue,
    render,
    sender,
    template_for,
    values,
)


def _now() -> datetime:
    return datetime.now(UTC)


MAX_BATCH = 50


def _contacted_for_job(
    db: Session, job_id: uuid.UUID, candidate_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    rows = db.scalars(
        select(OutreachMessage.candidate_id).where(
            OutreachMessage.job_id == job_id,
            OutreachMessage.candidate_id.in_(candidate_ids),
            OutreachMessage.direction == Direction.OUTBOUND,
            OutreachMessage.status.in_(compliance.STARTED),
        )
    )
    return {cid for cid in rows if cid is not None}


def choose_channel(
    db: Session, ctx: Sender, mode: str, candidate: Candidate, now: datetime
) -> tuple[Channel | None, compliance.Verdict]:
    order = {"auto": (Channel.SMS, Channel.EMAIL), "sms": (Channel.SMS,), "email": (Channel.EMAIL,)}
    verdict = compliance.Verdict(BlockReason.NO_ADDRESS)
    for channel in order[mode]:
        verdict = compliance.check(
            db,
            agency=ctx.agency,
            settings=ctx.settings,
            channel=channel,
            address=address_of(candidate, channel),
            candidate=candidate,
            kind=MessageKind.OUTREACH,
            now=now,
        )
        if verdict.block is None:
            return channel, verdict
    return None, verdict


@dataclass
class PlanEntry:
    match_id: uuid.UUID
    candidate: Candidate
    channel: Channel | None
    block: BlockReason | None
    send_after: datetime | None


@dataclass
class BatchResult:
    entries: list[PlanEntry]
    batch: OutreachBatch | None = None
    messages: list[OutreachMessage] = field(default_factory=list)


def _targets(
    db: Session, job_id: uuid.UUID, match_ids: list[uuid.UUID] | None, top_n: int
) -> list[Match]:
    stmt = select(Match).where(Match.job_id == job_id).options(selectinload(Match.candidate))
    if match_ids:
        return list(db.scalars(stmt.where(Match.id.in_(match_ids))))[:MAX_BATCH]
    stmt = stmt.where(Match.status.in_((MatchStatus.NEW, MatchStatus.SHORTLISTED)))
    stmt = stmt.order_by(Match.rank.asc().nulls_last(), Match.score.desc(), Match.id)
    return list(db.scalars(stmt.limit(min(top_n, MAX_BATCH))))


def contact_matches(
    tenant: TenantContext,
    job_id: uuid.UUID,
    *,
    mode: str,
    top_n: int,
    match_ids: list[uuid.UUID] | None,
    templates: dict[Channel, uuid.UUID | None],
    personalize: bool,
    dry_run: bool,
) -> BatchResult:
    """Plan (dry_run) or queue first messages to a job's top matches."""
    db = tenant.db
    job = open_job(db, job_id)
    ctx = sender(db, tenant.agency_id, tenant.user_id)
    texts = {channel: template_for(db, channel, templates.get(channel)) for channel in Channel}
    # Fails early, for every candidate at once, when the job lacks a value a template uses.
    for channel in (Channel.SMS, Channel.EMAIL) if mode == "auto" else (Channel(mode),):
        render(texts[channel], values(ctx, job, None))
    now = _now()
    matches = _targets(db, job_id, match_ids, top_n)
    contacted = _contacted_for_job(db, job_id, [m.candidate_id for m in matches])
    entries = []
    for match in matches:
        candidate = match.candidate
        if candidate.id in contacted:
            entries.append(
                PlanEntry(match.id, candidate, None, BlockReason.ALREADY_CONTACTED, None)
            )
            continue
        channel, verdict = choose_channel(db, ctx, mode, candidate, now)
        entries.append(PlanEntry(match.id, candidate, channel, verdict.block, verdict.send_after))
    result = BatchResult(entries)
    if dry_run:
        return result
    ready = [e for e in entries if e.channel is not None]
    if not ready:
        raise DomainError("None of these candidates can be contacted. See the reasons listed.")
    batch = OutreachBatch(
        id=uuid.uuid4(),
        job_id=job_id,
        requested_by_user_id=tenant.user_id,
        channel_mode=mode,
        personalize=personalize,
        requested_count=len(entries),
        queued_count=len(ready),
        skipped=[
            {"candidate_id": str(e.candidate.id), "reason": e.block.value}
            for e in entries
            if e.channel is None and e.block is not None
        ],
    )
    db.add(batch)
    log_activity(
        db,
        actor=tenant.actor,
        action="outreach_batch.created",
        entity_type="outreach_batch",
        entity_id=batch.id,
        metadata={"job_id": job_id, "queued": len(ready), "skipped": len(entries) - len(ready)},
    )
    for entry in ready:
        assert entry.channel is not None
        channel, text = entry.channel, texts[entry.channel]
        address = address_of(entry.candidate, channel)
        assert address is not None
        result.messages.append(
            queue(
                db,
                ctx,
                channel=channel,
                address=address,
                candidate=entry.candidate,
                job_id=job_id,
                rendered=render(text, values(ctx, job, entry.candidate)),
                verdict=compliance.Verdict(send_after=entry.send_after),
                kind=MessageKind.OUTREACH,
                personalize=personalize,
                template_id=text.id,
                batch_id=batch.id,
            )
        )
    result.batch = batch
    db.commit()
    return result
