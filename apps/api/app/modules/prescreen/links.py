"""Sending the pre-screen link when a reply is labelled `interested` (the C4 hook).

- offer() runs inside outreach's labelling transaction: it only records the screen and
  queues send_link, so no AI call holds that transaction open.
- send_link() builds the script (the AI writes the skill questions, outside a transaction),
  opens the chat, and queues the link through outreach's normal send path, on the channel the
  candidate replied on. Consent, opt-outs, limits and quiet hours apply as for any message,
  and delivery checks them again. A blocked link cancels the screen.
- One screen per candidate and job: never a second while one is open, and never again after
  one finished.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import run_after_commit
from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder, JobStatus
from app.modules.outreach import compliance, rendering, sending
from app.modules.outreach.models import Channel, MessageKind, OutreachMessage, OutreachThread
from app.modules.prescreen import agency_settings, chat, script
from app.modules.prescreen.models import CLOSED_FOR_GOOD, Prescreen, PrescreenStatus
from app.modules.submissions.models import Submission, SubmissionStatus

logger = logging.getLogger(__name__)

OPEN_JOB = (JobStatus.ACTIVE, JobStatus.ON_HOLD)


def _now() -> datetime:
    return datetime.now(UTC)


def link_url(token: str) -> str:
    return f"{get_settings().web_app_url.rstrip('/')}/s/{token}"


def offer(db: Session, message: OutreachMessage, *, actor: Actor) -> Prescreen | None:
    """Start a screen for the candidate and job of an `interested` reply, if none exists."""
    if message.job_id is None or message.candidate_id is None:
        return None
    agency = db.get(Agency, message.agency_id)
    job = db.get(JobOrder, message.job_id)
    if agency is None or not agency.recruitment_enabled:
        return None  # Recruitment is off: a screen would wait for a link that is never sent
    if job is None or job.status not in OPEN_JOB:
        return None
    if db.scalar(
        select(Submission.id).where(
            Submission.candidate_id == message.candidate_id,
            Submission.job_id == message.job_id,
            Submission.status != SubmissionStatus.WITHDRAWN,
        )
    ):
        return (
            None  # already submitted: a reply to a later text (a start date) isn't an application
        )
    settings = agency_settings.load(agency)
    if not settings.auto_send:
        return None
    now = _now()
    existing = db.scalars(
        select(Prescreen).where(
            Prescreen.candidate_id == message.candidate_id,
            Prescreen.job_id == message.job_id,
            Prescreen.status.in_((PrescreenStatus.ACTIVE, *CLOSED_FOR_GOOD)),
        )
    ).all()
    for screen in existing:
        if screen.status is PrescreenStatus.ACTIVE and screen.expires_at <= now:
            chat.expire(db, screen)
            continue
        return None
    screen = Prescreen(
        id=uuid.uuid4(),
        job_id=message.job_id,
        candidate_id=message.candidate_id,
        thread_id=message.thread_id,
        source_message_id=message.id,
        expires_at=now + timedelta(days=settings.link_days),
    )
    try:
        with db.begin_nested():
            db.add(screen)
    except IntegrityError:  # another reply opened one at the same moment
        return None
    log_activity(
        db,
        actor=actor,
        action="prescreen.created",
        entity_type="prescreen",
        entity_id=screen.id,
        metadata={"job_id": job.id, "candidate_id": message.candidate_id, "message_id": message.id},
    )
    from app.modules.prescreen.tasks import send_link as task

    args = (str(message.agency_id), str(screen.id))
    run_after_commit(db, lambda: task.delay(*args))
    return screen


def _link_message(
    channel: Channel, *, name: str, title: str, url: str, days: int, signature: str
) -> rendering.Rendered:
    if channel is Channel.SMS:
        return rendering.Rendered(
            None,
            f"Thanks, {name}! Next step for the {title} role: a few quick questions, about "
            f"5 minutes. {url}",
        )
    body = (
        f"Hi {name},\n\nThanks for your interest in the {title} role. The next step is a few "
        f"quick questions; it takes about 5 minutes:\n\n{url}\n\n"
        f"The link works for {days} days.\n\n{signature}"
    )
    return rendering.Rendered(f"Next step: {title}", body)


def _queue_link(
    db: Session, screen: Prescreen, thread: OutreachThread, candidate: Candidate, title: str
) -> None:
    ctx = sending.sender(db, screen.agency_id, thread.owner_user_id)
    now = _now()
    # The candidate usually just wrote, so this is a reply: no limits or quiet hours.
    kind = (
        MessageKind.REPLY if compliance.recently_wrote(db, thread.id, now) else MessageKind.OUTREACH
    )
    verdict = compliance.check(
        db,
        agency=ctx.agency,
        settings=ctx.settings,
        channel=thread.channel,
        address=thread.address,
        candidate=candidate,
        kind=kind,
        now=now,
    )
    if verdict.block is not None:
        screen.status, screen.block_reason = PrescreenStatus.CANCELLED, verdict.block.value
        chat.log_event(db, screen, "link_blocked", reason=verdict.block.value)
        return
    days = agency_settings.load(ctx.agency).link_days
    rendered = _link_message(
        thread.channel,
        name=rendering.first_name(candidate.full_name),
        title=title,
        url=link_url(screen.token),
        days=days,
        signature=ctx.user_name or ctx.agency.name,
    )
    message = sending.queue(
        db,
        ctx,
        channel=thread.channel,
        address=thread.address,
        candidate=candidate,
        job_id=screen.job_id,
        rendered=rendered,
        verdict=verdict,
        kind=kind,
        personalize=False,
        thread=thread,
    )
    db.flush()  # the message row first: no relationship tells the unit of work the order
    screen.link_message_id = message.id
    chat.log_event(db, screen, "link_queued", message_id=message.id, channel=thread.channel)


def send_link(agency_id: uuid.UUID, prescreen_id: uuid.UUID) -> None:
    """Celery task body. If it fails, the screen is cancelled, so the candidate's next
    "interested" reply starts a new one instead of waiting out the link's days."""
    try:
        _send_link(agency_id, prescreen_id)
    except Exception:
        logger.exception("pre-screen link %s failed", prescreen_id)
        with tenant_session(agency_id) as db:
            screen = db.scalar(
                select(Prescreen).where(Prescreen.id == prescreen_id).with_for_update()
            )
            if screen is None or screen.status is not PrescreenStatus.ACTIVE:
                return
            if screen.link_message_id is not None:
                return  # the link is out; the screen works
            screen.status, screen.block_reason = PrescreenStatus.CANCELLED, "error"
            chat.log_event(db, screen, "link_failed")
            db.commit()


def _send_link(agency_id: uuid.UUID, prescreen_id: uuid.UUID) -> None:
    with tenant_session(agency_id) as db:
        screen = db.get(Prescreen, prescreen_id)
        if screen is None or screen.status is not PrescreenStatus.ACTIVE or screen.questions:
            return
        job, agency = db.get(JobOrder, screen.job_id), db.get(Agency, agency_id)
        if job is None or agency is None:
            return
        data = script.script_input(job, agency.name, agency_settings.load(agency))
    built = script.build(data)
    with tenant_session(agency_id) as db:
        screen = db.scalar(select(Prescreen).where(Prescreen.id == prescreen_id).with_for_update())
        if screen is None or screen.status is not PrescreenStatus.ACTIVE or screen.questions:
            return
        thread = db.get(OutreachThread, screen.thread_id)
        candidate = db.get(Candidate, screen.candidate_id)
        assert thread is not None and candidate is not None
        screen.questions, screen.prompt_id, screen.model = (
            built.questions,
            built.prompt_id,
            built.model,
        )
        chat.open_chat(
            db,
            screen,
            name=rendering.first_name(candidate.full_name),
            job_title=data.title,
            agency=data.agency_name,
        )
        _queue_link(db, screen, thread, candidate, data.title)
        db.commit()
