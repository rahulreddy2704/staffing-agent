"""Celery app for slow work: sending, parsing, embeddings, bulk LLM calls.

Run a worker with: celery -A app.workers.celery_app worker --loglevel=INFO
Enqueue from services with run_after_commit() so tasks only see committed rows.
"""

from celery import Celery

# A worker never imports app/main.py, so register every model here. Otherwise a task that
# loads a model with a relationship to one nobody imported fails to configure the mappers,
# and every later task in that process fails with it (tests/core/test_worker_boot.py).
from app import models as _models  # noqa: F401
from app.core.config import get_settings
from app.workers.schedules import BEAT_SCHEDULE

settings = get_settings()

celery_app = Celery(
    "staffpilot",
    broker=settings.redis_url,
    include=[
        "app.modules.analytics.tasks",
        "app.modules.ats.tasks",
        "app.modules.auth.tasks",
        "app.modules.bench.tasks",
        "app.modules.billing.tasks",
        "app.modules.candidates.tasks",
        "app.modules.hotlists.tasks",
        "app.modules.jobs.tasks",
        "app.modules.matching.tasks",
        "app.modules.nudges.tasks",
        "app.modules.outreach.tasks",
        "app.modules.preparation.tasks",
        "app.modules.prescreen.tasks",
        "app.modules.requirements.tasks",
        "app.modules.retention.tasks",
        "app.modules.scheduling.tasks",
        "app.modules.sources.tasks",
        "app.modules.submissions.tasks",
    ],
)
celery_app.conf.update(
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=True,
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    beat_schedule=BEAT_SCHEDULE,
)
