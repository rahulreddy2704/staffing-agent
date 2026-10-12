"""Periodic jobs for Celery beat, keyed by schedule name. Run beat with:
celery -A app.workers.celery_app beat --loglevel=INFO

Follow-up nudges (C9) and reactivation campaigns (C10) register here too.
"""

from typing import Any

from celery.schedules import crontab

BEAT_SCHEDULE: dict[str, dict[str, Any]] = {
    # BS1: queue a run for every requirement source whose schedule says it's due.
    "sources.dispatch_due": {"task": "sources.dispatch_due", "schedule": 300.0},
    # BS3: every bench consultant's hotlist, before the US workday (6 am Eastern standard).
    "hotlists.daily": {"task": "hotlists.daily", "schedule": crontab(hour=11, minute=0)},
    # BS6: last week's bench numbers to each agency's owners (Monday, 9 am US Eastern).
    "bench.weekly_digest": {
        "task": "bench.weekly_digest",
        "schedule": crontab(day_of_week="mon", hour=13, minute=0),
    },
    # C4: release texts held for quiet hours; recover messages whose send task was lost.
    "outreach.dispatch_due": {"task": "outreach.dispatch_due", "schedule": 60.0},
    # C8: interview reminders (24 h and 1 h before), and calendar or email work that was missed.
    "scheduling.dispatch": {"task": "scheduling.dispatch", "schedule": 60.0},
}
