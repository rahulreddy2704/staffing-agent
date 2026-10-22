"""Celery tasks for ATS sync."""

import uuid
from datetime import UTC, datetime

from celery import shared_task
from sqlalchemy import text

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.ats.models import AtsConnection, ATSConnectionStatus, AtsRun
from app.modules.ats.sync import sync_candidates, sync_jobs


@shared_task(bind=True, max_retries=3)
def run_ats_sync(self, agency_id: str, connection_id: str) -> dict:
    """Pull one ATS connection, retaining failed checkpoints for retry."""
    try:
        with tenant_session(uuid.UUID(agency_id)) as db:
            locked = db.scalar(
                text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"ats:{agency_id}:{connection_id}"},
            )
            if not locked:
                return {"status": "skipped", "reason": "sync already in progress"}

            conn = db.get(AtsConnection, uuid.UUID(connection_id))
            if not conn or conn.status == ATSConnectionStatus.DISCONNECTED:
                return {"status": "skipped", "reason": "connection not connected"}

            cursor_before = dict(conn.cursor or {})
            conn.cursor = {"_started_at": datetime.now(UTC).isoformat(), **cursor_before}
            run = AtsRun(
                agency_id=uuid.UUID(agency_id),
                connection_id=uuid.UUID(connection_id),
                started_at=datetime.now(UTC),
                finished_at=datetime.now(UTC),
            )
            db.add(run)
            db.flush()

            # Pull candidates
            pulled_candidates, errors_candidates = sync_candidates(
                db, uuid.UUID(agency_id), conn, run
            )
            run.pulled_count += pulled_candidates
            if errors_candidates:
                run.error_log = {**run.error_log, "candidates": errors_candidates}

            # Pull jobs
            pulled_jobs, errors_jobs = sync_jobs(db, uuid.UUID(agency_id), conn, run)
            run.pulled_count += pulled_jobs
            if errors_jobs:
                run.error_log = {**run.error_log, "jobs": errors_jobs}

            run.finished_at = datetime.now(UTC)
            if run.error_count == 0:
                if not any(conn.cursor.get(stream) for stream in ("candidates", "jobs")):
                    conn.last_run_at = datetime.fromisoformat(conn.cursor["_started_at"])
                    conn.cursor = {}
                conn.status = ATSConnectionStatus.CONNECTED
                conn.last_error = None
            else:
                conn.cursor = cursor_before
                conn.status = ATSConnectionStatus.FAILED
                conn.last_error = f"{run.error_count} errors during sync"

            db.add(run)
            db.add(conn)
            log_activity(
                db,
                actor=Actor.system(),
                action="ats.synced",
                entity_type="ats_connection",
                entity_id=conn.id,
                metadata={"pulled_count": run.pulled_count, "error_count": run.error_count},
            )
            db.commit()

            return {
                "status": "completed",
                "pulled_count": run.pulled_count,
                "error_count": run.error_count,
            }

    except Exception as exc:
        # Retry with exponential backoff
        raise self.retry(exc=exc, countdown=60 * (2**self.request.retries)) from exc
