"""Human-approved campaigns reuse matching eligibility and the consent-enforcing outbox."""

import calendar
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobKind, JobOrder, JobStatus
from app.modules.matching.filters import JobCriteria, eligible
from app.modules.matching.models import Match, MatchStatus
from app.modules.nudges.models import Placement
from app.modules.outreach import compliance, rendering, sending
from app.modules.outreach.models import Channel, MessageKind, OutreachMessage
from app.modules.reactivation.models import Campaign, CampaignStatus, Recipient, Response
from app.modules.reactivation.schemas import (
    CampaignDetail,
    CampaignIn,
    CampaignOut,
    FitJob,
    PreviewItem,
    RecipientOut,
)
from app.modules.submissions.models import Submission


def months_ago(now: datetime, months: int) -> datetime:
    year, month = divmod(now.year * 12 + now.month - 1 - months, 12)
    month += 1
    return now.replace(
        year=year, month=month, day=min(now.day, calendar.monthrange(year, month)[1])
    )


def campaign(db: Session, campaign_id: uuid.UUID, *, lock: bool = False) -> Campaign:
    stmt = select(Campaign).where(Campaign.id == campaign_id)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise NotFoundError("Campaign not found.")
    return row


def list_campaigns(tenant: TenantContext) -> list[CampaignOut]:
    return [
        CampaignOut.model_validate(row)
        for row in tenant.db.scalars(
            select(Campaign).order_by(Campaign.created_at.desc()).limit(100)
        )
    ]


def create(tenant: TenantContext, data: CampaignIn) -> Campaign:
    if data.job_ids:
        found = set(
            tenant.db.scalars(
                select(JobOrder.id).where(
                    JobOrder.id.in_(data.job_ids),
                    JobOrder.kind == JobKind.CLIENT_JOB_ORDER,
                    JobOrder.status == JobStatus.ACTIVE,
                )
            )
        )
        if found != set(data.job_ids):
            raise DomainError("Choose active client job orders from this agency.")
    row = Campaign(id=uuid.uuid4(), **data.model_dump(), created_by_user_id=tenant.user_id)
    tenant.db.add(row)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="reactivation_campaign.created",
        entity_type="reactivation_campaign",
        entity_id=row.id,
    )
    tenant.db.commit()
    return row


def _jobs(db: Session, row: Campaign) -> list[JobOrder]:
    stmt = select(JobOrder).where(
        JobOrder.status == JobStatus.ACTIVE,
        JobOrder.kind == JobKind.CLIENT_JOB_ORDER,
    )
    if row.job_ids:
        stmt = stmt.where(JobOrder.id.in_(row.job_ids))
    return list(db.scalars(stmt.order_by(JobOrder.id)))


def _channel(db: Session, ctx: sending.Sender, row: Campaign, candidate: Candidate):
    channels = tuple(Channel) if row.channel_mode == "auto" else (Channel(row.channel_mode),)
    for channel in channels:
        address = sending.address_of(candidate, channel)
        verdict = compliance.check(
            db,
            agency=ctx.agency,
            settings=ctx.settings,
            channel=channel,
            address=address,
            candidate=candidate,
            kind=MessageKind.OUTREACH,
        )
        if verdict.block is None and address:
            return channel, address, verdict
    return None


def _wording(ctx: sending.Sender, candidate: Candidate, channel: Channel, token: str):
    link = f"{get_settings().web_app_url.rstrip('/')}/a/{token}"
    body = (
        f"Hi {rendering.first_name(candidate.full_name)}, are you open to new roles? "
        f"{ctx.agency.name} has openings that may fit your experience. "
        f"Update your availability and rate, or stop these messages: {link}"
    )
    subject = "Are you open to new roles?" if channel is Channel.EMAIL else None
    return rendering.Rendered(subject, body)


def _fits(db: Session, row: Campaign, candidate_ids: list[uuid.UUID] | None = None):
    now = datetime.now(UTC)
    already_sent = exists(
        select(Recipient.id).where(
            Recipient.campaign_id == row.id,
            Recipient.candidate_id == Candidate.id,
        )
    )
    snoozed = exists(
        select(Recipient.id).where(
            Recipient.candidate_id == Candidate.id,
            Recipient.snoozed_until > now,
        )
    )
    grouped: dict[uuid.UUID, tuple[Candidate, list[FitJob]]] = {}
    for job in _jobs(db, row):
        stmt = (
            select(Candidate, Match.score)
            .join(Match, Match.candidate_id == Candidate.id)
            .where(
                Match.job_id == job.id,
                Match.rank.is_not(None),
                Match.status != MatchStatus.REJECTED,
                eligible(JobCriteria.from_job(job)),
                func.coalesce(Candidate.last_contacted_at, Candidate.created_at)
                <= months_ago(now, row.months),
                ~already_sent,
                ~snoozed,
            )
            .order_by(Match.score.desc(), Candidate.id)
        )
        if candidate_ids is not None:
            stmt = stmt.where(Candidate.id.in_(candidate_ids))
        else:
            stmt = stmt.limit(50)
        for candidate, score in db.execute(stmt):
            entry = grouped.setdefault(candidate.id, (candidate, []))
            entry[1].append(FitJob(job_id=job.id, title=job.title, score=score))
    return sorted(
        grouped.values(), key=lambda pair: (-max(j.score for j in pair[1]), str(pair[0].id))
    )


def preview(tenant: TenantContext, campaign_id: uuid.UUID) -> list[PreviewItem]:
    row = campaign(tenant.db, campaign_id)
    if row.status is CampaignStatus.CLOSED:
        raise ConflictError("This campaign is closed.")
    ctx = sending.sender(tenant.db, tenant.agency_id, tenant.user_id)
    items = []
    for candidate, fits in _fits(tenant.db, row):
        choice = _channel(tenant.db, ctx, row, candidate)
        if choice is None:
            continue
        channel, _, verdict = choice
        wording = _wording(ctx, candidate, channel, "your-private-link")
        items.append(
            PreviewItem(
                candidate_id=candidate.id,
                full_name=candidate.full_name,
                channel=channel,
                fit_jobs=fits,
                subject=wording.subject,
                body=wording.body,
                send_after=verdict.send_after,
            )
        )
        if len(items) >= row.batch_size:
            break
    return items


def send(tenant: TenantContext, campaign_id: uuid.UUID, candidate_ids: list[uuid.UUID]) -> int:
    db = tenant.db
    row = campaign(db, campaign_id, lock=True)
    if row.status is CampaignStatus.CLOSED:
        raise ConflictError("This campaign is closed.")
    selected = sorted(set(candidate_ids))
    if len(selected) > row.batch_size:
        raise DomainError("This selection exceeds the campaign batch size.")
    # Serialize overlapping campaigns so queued messages count toward the shared limits.
    list(
        db.scalars(
            select(Candidate)
            .where(Candidate.id.in_(selected))
            .order_by(Candidate.id)
            .with_for_update()
        )
    )
    existing = set(
        db.scalars(
            select(Recipient.candidate_id).where(
                Recipient.campaign_id == row.id,
                Recipient.candidate_id.in_(selected),
            )
        )
    )
    fits = _fits(db, row, selected)
    if {candidate.id for candidate, _ in fits} != set(selected) - existing:
        raise ConflictError("The candidate selection changed. Preview this campaign again.")
    ctx = sending.sender(db, tenant.agency_id, tenant.user_id)
    for candidate, jobs in fits:
        choice = _channel(db, ctx, row, candidate)
        if choice is None:
            raise ConflictError("Consent or sending limits changed. Preview this campaign again.")
        channel, address, verdict = choice
        token = secrets.token_hex(16)
        message = sending.queue(
            db,
            ctx,
            channel=channel,
            address=address,
            candidate=candidate,
            job_id=None,
            rendered=_wording(ctx, candidate, channel, token),
            verdict=verdict,
            kind=MessageKind.OUTREACH,
            personalize=False,
        )
        db.flush()
        recipient = Recipient(
            id=uuid.uuid4(),
            campaign_id=row.id,
            candidate_id=candidate.id,
            message_id=message.id,
            token=token,
            channel=channel,
            fit_jobs=[job.model_dump(mode="json") for job in jobs],
            best_score=max(job.score for job in jobs),
            expires_at=datetime.now(UTC) + timedelta(days=30),
        )
        db.add(recipient)
        log_activity(
            db,
            actor=tenant.actor,
            action="reactivation_recipient.created",
            entity_type="reactivation_recipient",
            entity_id=recipient.id,
            metadata={"campaign_id": row.id, "candidate_id": candidate.id},
        )
    if fits:
        row.status = CampaignStatus.ACTIVE
        log_activity(
            db,
            actor=tenant.actor,
            action="reactivation_campaign.sent",
            entity_type="reactivation_campaign",
            entity_id=row.id,
            metadata={"queued": len(fits)},
        )
    db.commit()
    return len(fits)


def detail(tenant: TenantContext, campaign_id: uuid.UUID) -> CampaignDetail:
    db = tenant.db
    row = campaign(db, campaign_id)
    recipients = [
        RecipientOut(
            candidate_id=c.id,
            full_name=c.full_name,
            channel=r.channel,
            status=m.status,
            response=r.response,
            responded_at=r.responded_at,
            fit_jobs=r.fit_jobs,
        )
        for r, c, m in db.execute(
            select(Recipient, Candidate, OutreachMessage)
            .join(Candidate, Candidate.id == Recipient.candidate_id)
            .join(OutreachMessage, OutreachMessage.id == Recipient.message_id)
            .where(Recipient.campaign_id == row.id)
            .order_by(Recipient.created_at.desc())
        )
    ]
    placements = (
        db.scalar(
            select(func.count(func.distinct(Placement.id)))
            .select_from(Placement)
            .join(Submission, Submission.id == Placement.submission_id)
            .join(Recipient, Recipient.candidate_id == Submission.candidate_id)
            .where(
                Recipient.campaign_id == row.id,
                Recipient.response == Response.OPEN,
                Placement.created_at >= Recipient.responded_at,
            )
        )
        or 0
    )
    return CampaignDetail(
        **CampaignOut.model_validate(row).model_dump(), recipients=recipients, placements=placements
    )


def close(tenant: TenantContext, campaign_id: uuid.UUID) -> Campaign:
    row = campaign(tenant.db, campaign_id, lock=True)
    if row.status is not CampaignStatus.CLOSED:
        row.status, row.closed_at = CampaignStatus.CLOSED, datetime.now(UTC)
        log_activity(
            tenant.db,
            actor=tenant.actor,
            action="reactivation_campaign.closed",
            entity_type="reactivation_campaign",
            entity_id=row.id,
        )
        tenant.db.commit()
    return row
