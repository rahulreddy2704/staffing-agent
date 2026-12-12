"""Periodic jobs for Celery beat, keyed by schedule name. Run beat with:
celery -A app.workers.celery_app beat --loglevel=INFO

Follow-up nudges (C9) and reactivation campaigns (C10) register here too.
"""

from typing import Any

from celery.schedules import crontab

BEAT_SCHEDULE: dict[str, dict[str, Any]] = {
    # BS8: clear held and bench-fit posting text after 72 h, and delete expired gate records.
    "requirements.gate_purge": {"task": "requirements.gate_purge", "schedule": 3600.0},
    # BS1: queue a run for every requirement source whose schedule says it's due.
    "sources.dispatch_due": {"task": "sources.dispatch_due", "schedule": 300.0},
    # BS3: every bench consultant's hotlist, before the US workday (6 am Eastern standard).
    "hotlists.daily": {"task": "hotlists.daily", "schedule": crontab(hour=11, minute=0)},
    # BS6: last week's bench numbers to each agency's owners (Monday, 9 am US Eastern).
    "bench.weekly_digest": {
        "task": "bench.weekly_digest",
        "schedule": crontab(day_of_week="mon", hour=13, minute=0),
    },
    # C7: last week's recruiting numbers to each agency's owners (Monday, same clock as bench).
    "analytics.weekly_digest": {
        "task": "analytics.weekly_digest",
        "schedule": crontab(day_of_week="mon", hour=13, minute=0),
    },
    # C4: release texts held for quiet hours; recover messages whose send task was lost.
    "outreach.dispatch_due": {"task": "outreach.dispatch_due", "schedule": 60.0},
    # Retention: anonymise candidates past each agency's inactivity limit (pending legal review).
    "retention.sweep": {"task": "retention.sweep", "schedule": crontab(hour=2, minute=30)},
    # C9: do every follow-up rule step that is due (nudges, client reminders, ghosting flags).
    "nudges.evaluate": {"task": "nudges.evaluate", "schedule": 300.0},
    # C8: interview reminders (24 h and 1 h before), and calendar or email work that was missed.
    "scheduling.dispatch": {"task": "scheduling.dispatch", "schedule": 60.0},
}
