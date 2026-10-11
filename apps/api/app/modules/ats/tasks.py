"""Celery tasks for ATS sync."""

import uuid
from datetime import datetime

from celery import shared_task
from sqlalchemy import text

from app.core.tenancy import tenant_session
from app.modules.ats.models import AtsConnection, ATSConnectionStatus, AtsRun
from app.modules.ats.sync import sync_candidates, sync_jobs


@shared_task(bind=True, max_retries=3)
def run_ats_sync(self, agency_id: str, connection_id: str) -> dict:
    """Sync one ATS connection: pull candidates and jobs, push queued submittals."""
    try:
        with tenant_session(uuid.UUID(agency_id)) as db:
            # Advisory lock to prevent concurrent syncs on same connection
            lock_id = int(uuid.UUID(connection_id).int % (2**31))
            try:
                db.execute(text(f"SELECT pg_advisory_lock({lock_id})"))
            except Exception:
                return {"status": "skipped", "reason": "sync already in progress"}

            conn = db.get(AtsConnection, uuid.UUID(connection_id))
            if not conn or conn.status == ATSConnectionStatus.DISCONNECTED:
                return {"status": "skipped", "reason": "connection not connected"}

            run = AtsRun(
                agency_id=uuid.UUID(agency_id),
                connection_id=uuid.UUID(connection_id),
                started_at=datetime.utcnow(),
                finished_at=datetime.utcnow(),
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

            run.finished_at = datetime.utcnow()
            conn.last_run_at = datetime.utcnow()
            if run.error_count == 0:
                conn.status = ATSConnectionStatus.CONNECTED
                conn.last_error = None
            else:
                conn.status = ATSConnectionStatus.FAILED
                conn.last_error = f"{run.error_count} errors during sync"

            db.add(run)
            db.add(conn)
            db.commit()

            return {
                "status": "completed",
                "pulled_count": run.pulled_count,
                "error_count": run.error_count,
            }

    except Exception as exc:
        # Retry with exponential backoff
        raise self.retry(
            exc=exc, countdown=60 * (2**self.request.retries)
        ) from exc
