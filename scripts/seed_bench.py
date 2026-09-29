"""Demo bench for scripts/seed.py: 40 of each agency's candidates put on the bench (BS0), through
the real candidate edit, so validation, days on bench and activities work as in the app.

A realistic mix: mostly H-1B and OPT consultants (as on most US bench teams), target rates of
$45-95/hr, statuses from on bench to placed, bench dates 1-120 days ago, and a marketing owner
from the team. Deterministic (fixed seed) and skipped when the agency already has a bench.
"""

import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.core.security import Role
from app.core.tenancy import TenantContext, tenant_session
from app.modules.auth.models import User
from app.modules.candidates import service as candidates
from app.modules.candidates.models import Candidate, CandidateStatus
from app.modules.candidates.schemas import CandidateUpdateIn

BENCH_SIZE = 40
# (visa, how many): 40 in all.
VISAS = [
    ("h1b", 12), ("opt_ead", 6), ("stem_opt_ead", 5), ("gc_ead", 5),
    ("h4_ead", 4), ("green_card", 4), ("us_citizen", 4),
]  # fmt: skip
STATUSES = ["on_bench"] * 14 + ["marketing"] * 12 + ["submitted"] * 6 + ["interviewing"] * 4
STATUSES += ["paused"] * 2 + ["placed"] * 2
PLACES = ["Dallas, TX", "Austin, TX", "Charlotte, NC", "Atlanta, GA", "Chicago, IL", "Phoenix, AZ"]


def _terms(visa: str, rng: random.Random) -> list[str]:
    if visa in ("h1b", "opt_ead", "stem_opt_ead", "h4_ead"):
        return ["c2c", "w2"] if rng.random() < 0.7 else ["c2c"]
    return rng.choice([["w2"], ["c2c", "w2"], ["c2c", "w2", "1099"]])


def seed_bench(agency_id: uuid.UUID, owner_id: uuid.UUID, seed: int = 20260929) -> int:
    """Put BENCH_SIZE active candidates on the bench unless someone already is. Returns the
    bench size after."""
    with tenant_session(agency_id) as db:
        existing = (
            db.scalar(select(func.count()).select_from(Candidate).where(Candidate.is_bench)) or 0
        )
        if existing:
            return existing
        rng = random.Random(seed)
        tenant = TenantContext(db=db, agency_id=agency_id, user_id=owner_id, role=Role.OWNER)
        team = [
            u.id for u in db.scalars(select(User).where(User.is_active).order_by(User.created_at))
        ]
        pool = list(
            db.scalars(
                select(Candidate.id)
                .where(Candidate.status == CandidateStatus.ACTIVE)
                .order_by(Candidate.name_key, Candidate.id)
            )
        )
        chosen = rng.sample(pool, min(BENCH_SIZE, len(pool)))
        visas = [visa for visa, count in VISAS for _ in range(count)]
        statuses = list(STATUSES)
        rng.shuffle(visas)
        rng.shuffle(statuses)
        today = datetime.now(UTC).date()
        for index, candidate_id in enumerate(chosen):
            visa = visas[index % len(visas)]
            low = rng.randrange(45, 86, 5)
            expiry = (
                today + timedelta(days=rng.randint(20, 900))
                if visa not in ("green_card", "us_citizen")
                else None
            )
            candidates.update_candidate(
                tenant,
                candidate_id,
                CandidateUpdateIn(
                    is_bench=True,
                    bench_status=statuses[index % len(statuses)],
                    bench_since=today - timedelta(days=rng.randint(1, 120)),
                    work_authorization=visa,
                    visa_expiry=expiry,
                    target_rate_min=Decimal(low),
                    target_rate_max=Decimal(low + rng.choice([5, 10])),
                    target_rate_unit="hour",
                    tax_terms_ok=_terms(visa, rng),
                    relocation_ok=rng.choice([True, True, False, None]),
                    preferred_locations=rng.sample(PLACES, rng.randint(0, 2)),
                    remote_only=rng.random() < 0.15,
                    marketing_owner_user_id=team[index % len(team)] if team else None,
                ),
            )
        return db.scalar(select(func.count()).select_from(Candidate).where(Candidate.is_bench)) or 0
