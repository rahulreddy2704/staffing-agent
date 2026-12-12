"""Rule 18: a consultant goes to an end client once, whichever vendor posted the role.

BS4's verification checklist calls find_duplicate() too, and BS3's hotlists and requirement
matching call sent_by_candidate(), so this module imports nothing from submissions.service
(or preparation). Callers that go on to send hold a lock on the candidate row, so two
recruiters can't both pass the check for the same consultant at once.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.modules.candidates import normalize
from app.modules.jobs.models import JobOrder
from app.modules.submissions.models import Submission
from app.modules.submissions.requirement import same_role_job_ids

# Legal-form words that don't tell companies apart ("Acme Inc." is "Acme").
_SUFFIXES = frozenset(
    {
        "inc", "incorporated", "llc", "llp", "lp", "ltd", "limited", "corp", "corporation",
        "co", "company", "plc", "na", "gmbh", "ag", "sa", "pvt", "private",
    }
)  # fmt: skip
# What vendors write when they won't name the client: not a name, so no key.
_UNNAMED = frozenset(
    {
        "confidential", "undisclosed", "not disclosed", "na", "n a", "none", "tbd", "unknown",
        "client", "end client", "direct client", "our client", "fortune 500 client",
    }
)  # fmt: skip
_NON_WORD = re.compile(r"[^a-z0-9]+")


def end_client_key(name: str | None) -> str | None:
    """The end client's name in the form BS2 groups requirements by (normalize.company_key),
    after dropping "The" and legal forms such as "N.A." or "LLP" that company_key keeps.

    None for a blank or placeholder name ("Confidential"), which can't identify a client.
    """
    if not name:
        return None
    # Dots go first, so "N.A." and "L.L.C." read as the words "na" and "llc".
    words = _NON_WORD.sub(" ", name.lower().replace(".", "")).split()
    if not words or " ".join(words) in _UNNAMED:
        return None
    if words[0] == "the" and len(words) > 1:
        words = words[1:]
    while len(words) > 1 and words[-1] in _SUFFIXES:
        words.pop()
    return normalize.company_key(" ".join(words))[:200] or None


def find_duplicate(
    db: Session,
    *,
    candidate_id: uuid.UUID,
    end_client: str | None,
    job_id: uuid.UUID,
    within_days: int | None = None,
    exclude_id: uuid.UUID | None = None,
) -> Submission | None:
    """The consultant's latest submission that already went out to the same end client (by
    name, or another job order of the same agency client), or for the same role (this job, or
    another vendor's posting of it). None if there isn't one.

    Only submissions that were sent count: "ready" ones haven't left the agency, and a
    withdrawn one counts only if it went out before it was withdrawn. `within_days` limits
    the look-back; None (the default) looks at every submission, as rule 18 asks.
    """
    job = db.get(JobOrder, job_id)
    role_jobs = same_role_job_ids(db, job) if job is not None else [job_id]
    same = [Submission.job_id.in_(role_jobs)]
    key = end_client_key(end_client)
    if key is not None:
        same.append(Submission.end_client_key == key)
    if job is not None and job.client_id is not None:
        # The agency's own client (C2/C6): any of its job orders is the same client, however
        # the end client was written on each.
        same.append(
            Submission.job_id.in_(select(JobOrder.id).where(JobOrder.client_id == job.client_id))
        )
    stmt = select(Submission).where(
        Submission.candidate_id == candidate_id,
        Submission.applied_at.is_not(None),
        or_(*same),
    )
    if exclude_id is not None:
        stmt = stmt.where(Submission.id != exclude_id)
    if within_days is not None:
        stmt = stmt.where(Submission.applied_at >= datetime.now(UTC) - timedelta(days=within_days))
    return db.scalar(stmt.order_by(Submission.applied_at.desc(), Submission.id).limit(1))


@dataclass(frozen=True, slots=True)
class Sent:
    """Where a consultant's profile already went: find_duplicate() for many jobs at once."""

    job_ids: frozenset[uuid.UUID] = frozenset()
    # BS2 dedupe groups of those jobs: another vendor's posting of the same role.
    group_ids: frozenset[uuid.UUID] = frozenset()
    client_keys: frozenset[str] = frozenset()
    # The agency's own client records (JobOrder.client_id), as find_duplicate() compares them.
    client_ids: frozenset[uuid.UUID] = frozenset()

    def blocks(
        self,
        job_id: uuid.UUID,
        group_id: uuid.UUID | None,
        client_key: str | None,
        client_id: uuid.UUID | None = None,
    ) -> bool:
        """Rule 18 would refuse sending the consultant to this job. That includes a job they
        were already sent to: a caller that keeps those (to show them as applied) checks first."""
        return (
            job_id in self.job_ids
            or (group_id is not None and group_id in self.group_ids)
            or (client_key is not None and client_key in self.client_keys)
            or (client_id is not None and client_id in self.client_ids)
        )


def sent_by_candidate(db: Session, candidate_ids: list[uuid.UUID]) -> dict[uuid.UUID, Sent]:
    """Each consultant's submissions that went out (the ones find_duplicate() counts)."""
    if not candidate_ids:
        return {}
    rows = db.execute(
        select(
            Submission.candidate_id,
            Submission.job_id,
            Submission.end_client_key,
            JobOrder.dedupe_group_id,
            JobOrder.client_id,
        )
        .join(JobOrder, JobOrder.id == Submission.job_id)
        .where(Submission.candidate_id.in_(candidate_ids), Submission.applied_at.is_not(None))
    )
    found: dict[uuid.UUID, tuple[set[uuid.UUID], set[uuid.UUID], set[str], set[uuid.UUID]]] = {}
    for candidate_id, job_id, client_key, group_id, client_id in rows:
        jobs, groups, clients, client_ids = found.setdefault(
            candidate_id, (set(), set(), set(), set())
        )
        jobs.add(job_id)
        if group_id is not None:
            groups.add(group_id)
        if client_key is not None:
            clients.add(client_key)
        if client_id is not None:
            client_ids.add(client_id)
    return {
        candidate_id: Sent(
            frozenset(jobs), frozenset(groups), frozenset(clients), frozenset(client_ids)
        )
        for candidate_id, (jobs, groups, clients, client_ids) in found.items()
    }
