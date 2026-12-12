"""Bench membership rules, shared by the candidate edit (candidates/service.py) and the bench's
bulk actions (bench/service.py). No HTTP, no commits: callers commit.

- Adding a candidate to the bench sets bench_status (default on_bench) and bench_since (default
  today). Removing them clears both; their visa, rates and preferences stay on the profile.
- Each change of membership or status logs its own activity (candidate.bench_added,
  candidate.bench_removed, candidate.bench_status_changed).
- Placed on the bench means placed: the candidate's status becomes placed too, so matching stops
  offering them. Moving back from placed makes an agency-placed candidate active again.
"""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import User
from app.modules.candidates.models import BenchStatus, Candidate, CandidateStatus, RateUnit

# Changed through set_membership(), not as plain fields.
MEMBERSHIP_FIELDS = frozenset({"is_bench", "bench_status"})


def today() -> date:
    return datetime.now(UTC).date()


def _sync_status(candidate: Candidate, previous: BenchStatus | None) -> None:
    # == rather than `is`, so a plain string from any caller compares correctly.
    placed = candidate.bench_status == BenchStatus.PLACED
    if placed and candidate.status != CandidateStatus.DO_NOT_USE:
        candidate.status = CandidateStatus.PLACED
    elif previous == BenchStatus.PLACED and candidate.status == CandidateStatus.PLACED:
        candidate.status = CandidateStatus.ACTIVE


def set_membership(
    db: Session,
    actor: Actor,
    candidate: Candidate,
    *,
    is_bench: bool | None,
    status: BenchStatus | None,
    since: date | None = None,
) -> bool:
    """Apply a bench membership or status change. Returns whether anything changed.

    is_bench=False removes the candidate; is_bench=True (or a status for someone not on the
    bench) adds them; a status for someone on the bench changes it."""
    previous = candidate.bench_status
    if is_bench is False:
        if not candidate.is_bench:
            return False
        candidate.is_bench, candidate.bench_status, candidate.bench_since = False, None, None
        _sync_status(candidate, previous)
        _log(db, actor, candidate, "candidate.bench_removed", {"from": previous})
        return True
    if not candidate.is_bench:
        if is_bench is None and status is None:
            return False
        candidate.is_bench = True
        candidate.bench_status = status or BenchStatus.ON_BENCH
        candidate.bench_since = since or today()
        _sync_status(candidate, None)
        _log(db, actor, candidate, "candidate.bench_added", {"status": candidate.bench_status})
        from app.modules.requirements import gate  # gate imports the bench filters

        gate.queue_regate(db, candidate.agency_id)  # BS8b: held postings may now fit
        return True
    if status is None or status == previous:
        return False
    candidate.bench_status = status
    _sync_status(candidate, previous)
    _log(db, actor, candidate, "candidate.bench_status_changed", {"from": previous, "to": status})
    return True


def _log(db: Session, actor: Actor, candidate: Candidate, action: str, metadata: dict) -> None:
    log_activity(
        db,
        actor=actor,
        action=action,
        entity_type="candidate",
        entity_id=candidate.id,
        metadata=metadata,
    )


def check_owner(db: Session, user_id: uuid.UUID | None) -> None:
    if user_id is None:
        return
    owner = db.get(User, user_id)
    if owner is None or not owner.is_active:
        raise DomainError("The marketing owner must be an active team member.")


def check_fields(candidate: Candidate) -> None:
    """The bench fields make sense together (after changes were applied)."""
    if candidate.bench_since is not None and not candidate.is_bench:
        raise DomainError("Only a consultant on the bench has a bench start date.")
    if candidate.bench_since is not None and candidate.bench_since > today():
        raise DomainError("The bench start date can't be in the future.")
    low, high = candidate.target_rate_min, candidate.target_rate_max
    if low is not None and high is not None and low > high:
        raise DomainError("The minimum target rate is above the maximum.")
    has_rate = low is not None or high is not None
    if has_rate and candidate.target_rate_unit is None:
        raise DomainError("Say whether the target rates are per hour or per year.")
    if not has_rate:
        candidate.target_rate_unit = None


def target_rate_unit_default(changes: dict, candidate: Candidate) -> None:
    """A target rate sent without a unit is per hour (bench rates almost always are)."""
    rate_sent = any(
        changes.get(name) is not None for name in ("target_rate_min", "target_rate_max")
    )
    if rate_sent and "target_rate_unit" not in changes and candidate.target_rate_unit is None:
        changes["target_rate_unit"] = RateUnit.HOUR
