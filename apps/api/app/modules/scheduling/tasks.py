"""Celery tasks for interview scheduling. They receive ids only; the bodies live in
calendar_sync.py. An agency with Recruitment turned off gets no calendar work, reminders or
heads-ups; its interviews catch up when an owner turns Recruitment back on (the dispatcher
picks up whatever is owed)."""

import logging
import uuid

from app.modules.auth.access import recruitment_enabled_for
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="scheduling.process_interview")
def process_interview(agency_id: str, interview_id: str) -> None:
    from app.modules.scheduling import calendar_sync

    if recruitment_enabled_for(uuid.UUID(agency_id)):
        calendar_sync.process(uuid.UUID(agency_id), uuid.UUID(interview_id))
    else:
        logger.info(
            "agency %s has Recruitment turned off; interview %s waits", agency_id, interview_id
        )


@celery_app.task(name="scheduling.alert_other_times")
def alert_other_times(agency_id: str, offer_id: str) -> None:
    from app.modules.scheduling import calendar_sync

    if recruitment_enabled_for(uuid.UUID(agency_id)):
        calendar_sync.alert_other_times(uuid.UUID(agency_id), uuid.UUID(offer_id))


@celery_app.task(name="scheduling.dispatch")
def dispatch() -> None:
    from app.modules.scheduling import calendar_sync

    calendar_sync.dispatch()
