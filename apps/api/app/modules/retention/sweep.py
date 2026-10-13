"""The daily retention sweep: anonymise candidates inactive past their agency's limit."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.core.tenancy import cross_tenant_lookup, tenant_session
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.erasure import ANONYMISED_NAME, anonymise_candidate
from app.modules.candidates.models import Candidate
from app.modules.retention.policy import policy_for

logger = logging.getLogger(__name__)
DAYS_PER_MONTH = 30.44


def sweep_all(now: datetime | None = None) -> int:
    """Celery beat: every agency. Returns the candidates anonymised."""
    found = cross_tenant_lookup("lookup_all_agencies")
    total = 0
    for agency_id in found.agency_ids if found else []:
        try:
            total += sweep_agency(agency_id, now)
        except Exception:
            logger.exception("the retention sweep for agency %s failed", agency_id)
    return total


def sweep_agency(agency_id: uuid.UUID, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    anonymised = 0
    with tenant_session(agency_id) as db:
        agency = db.get(Agency, agency_id)
        months = policy_for(agency.settings if agency else None).anonymise_after_months
        cutoff = now - timedelta(days=months * DAYS_PER_MONTH)
        last_touch = func.greatest(
            Candidate.updated_at, func.coalesce(Candidate.last_contacted_at, Candidate.updated_at)
        )
        ids = list(
            db.scalars(
                select(Candidate.id).where(
                    last_touch < cutoff, Candidate.full_name != ANONYMISED_NAME
                )
            )
        )
        for candidate_id in ids:
            try:
                anonymise_candidate(db, candidate_id, Actor.system())
                anonymised += 1
            except Exception:
                db.rollback()
                logger.exception("could not anonymise candidate %s", candidate_id)
    return anonymised
