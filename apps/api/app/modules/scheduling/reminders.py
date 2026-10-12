"""Reminders 24 hours and 1 hour before an interview, and which are due. Idempotent: each
notice is claimed under a unique key per interview version (a reschedule starts fresh), so a
dispatcher that runs every minute, or twice at once, sends each reminder once.

A reminder is skipped when it isn't useful:
- the time was confirmed after the reminder's moment (booked 5 hours ahead: no 24 hour reminder);
- it is late (the 24 hour reminder with under 3 hours left; the 1 hour one after the start);
- the agency turned it off.
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.modules.auth.models import Agency, User
from app.modules.scheduling import agency_settings, notices
from app.modules.scheduling.models import Interview, InterviewStatus, NoticeKind, Party

WINDOWS = {
    # kind: (lead before the start, latest it is still worth sending)
    NoticeKind.REMINDER_24H: (timedelta(hours=24), timedelta(hours=3)),
    NoticeKind.REMINDER_1H: (timedelta(hours=1), timedelta(0)),
}


def due(
    interview: Interview,
    kind: NoticeKind,
    settings: agency_settings.SchedulingSettings,
    now: datetime,
) -> bool:
    if interview.status is not InterviewStatus.SCHEDULED:
        return False
    if kind is NoticeKind.REMINDER_24H and not settings.reminder_24h:
        return False
    if kind is NoticeKind.REMINDER_1H and not settings.reminder_1h:
        return False
    lead, cutoff = WINDOWS[kind]
    start = interview.starts_at
    return start - lead <= now < start - cutoff and interview.confirmed_at < start - lead


def queue_due(db: Session, interview: Interview, now: datetime) -> list[NoticeKind]:
    """Queue every reminder that is due now, to the candidate (outreach), the recruiter and the
    client contact (email). Returns the kinds it queued anything for."""
    agency = db.get(Agency, interview.agency_id)
    assert agency is not None
    settings = agency_settings.load(agency)
    recruiter = db.get(User, interview.recruiter_user_id)
    queued = []
    for kind in notices.REMINDERS:
        if not due(interview, kind, settings, now):
            continue
        notices.candidate_notice(db, interview, kind, now=now, deadline=interview.starts_at)
        notices.queue_party(
            db, interview, kind, Party.RECRUITER, recruiter.email if recruiter else None
        )
        if settings.remind_client:
            notices.queue_party(db, interview, kind, Party.CLIENT, interview.client_contact_email)
        queued.append(kind)
    return queued
