"""Builders for hotlist tests: open requirements, a refresh, and a submission that went out."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.jobs.models import ApplyMethod
from app.modules.submissions.duplicates import end_client_key
from app.modules.submissions.models import AppliedVia, Submission, SubmissionStatus
from tests.modules.matching.helpers import active_job
from tests.modules.submissions.helpers import set_job
from tests.support import API, Account


def open_requirement(
    client: TestClient,
    account: Account,
    admin_engine: Engine,
    title: str = "Senior Java Developer",
    **columns: Any,
) -> str:
    """An active Java job order (Dallas, hybrid, $70/hr) made an external requirement, with
    BS2's columns set directly. Returns the job id."""
    job = active_job(client, account, title=title)
    columns = {"kind": "external_requirement", "apply_method": "email"} | columns
    set_job(admin_engine, job["id"], **columns)
    return job["id"]


def refresh(client: TestClient, account: Account, candidate_id: str) -> dict[str, Any]:
    """Refresh one consultant's hotlist (Celery runs inline in tests) and return it."""
    response = client.post(
        f"{API}/candidates/{candidate_id}/hotlist/refresh", headers=account.headers
    )
    assert response.status_code == 202, response.text
    return hotlist(client, account, candidate_id)


def hotlist(client: TestClient, account: Account, candidate_id: str) -> dict[str, Any]:
    response = client.get(f"{API}/candidates/{candidate_id}/hotlist", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def listed(body: dict[str, Any]) -> list[str]:
    """The job ids on the list, best first (decided items that dropped off have no rank)."""
    return [item["job"]["id"] for item in body["items"] if item["rank"] is not None]


def sent(account: Account, candidate_id: str, job_id: str, end_client: str) -> None:
    """A submission of the consultant to this requirement that already went out."""
    now = datetime.now(UTC)
    with tenant_session(uuid.UUID(account.agency_id)) as db:
        submission = Submission(
            candidate_id=uuid.UUID(candidate_id),
            job_id=uuid.UUID(job_id),
            end_client=end_client,
            end_client_key=end_client_key(end_client),
            method=ApplyMethod.EMAIL,
            status=SubmissionStatus.APPLIED,
            status_changed_at=now,
            applied_at=now,
            applied_by_user_id=uuid.UUID(account.user_id),
            applied_via=AppliedVia.PORTAL,
        )
        db.add(submission)
        db.flush()
        log_activity(
            db,
            actor=Actor.system(),
            action="submission.applied",
            entity_type="submission",
            entity_id=submission.id,
            metadata={"via": "test"},
        )
        db.commit()
