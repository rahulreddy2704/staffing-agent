"""Periodic jobs for Celery beat, keyed by schedule name. Run beat with:
celery -A app.workers.celery_app beat --loglevel=INFO

Follow-up nudges (C9) and reactivation campaigns (C10) register here too.
"""

from typing import Any

BEAT_SCHEDULE: dict[str, dict[str, Any]] = {
    # BS1: queue a run for every requirement source whose schedule says it's due.
    "sources.dispatch_due": {"task": "sources.dispatch_due", "schedule": 300.0},
}
