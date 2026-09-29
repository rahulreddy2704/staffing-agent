"""Job-board searches built from the bench: the titles of consultants who are on the bench or
being marketed, most common first. A board source with `bench_searches` on runs these after
its own list, so the searches follow who needs a project today."""

import re
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.candidates.models import BenchStatus, Candidate
from app.modules.sources.adapters.base import SourceConfigError
from app.modules.sources.adapters.boards import MAX_SEARCHES

MARKETED = (BenchStatus.ON_BENCH, BenchStatus.MARKETING)


def bench_titles(db: Session, limit: int = MAX_SEARCHES) -> list[str]:
    """Distinct titles of marketed bench consultants, the most common first."""
    titles = db.scalars(
        select(Candidate.title).where(
            Candidate.is_bench, Candidate.bench_status.in_(MARKETED), Candidate.title.is_not(None)
        )
    )
    counts: Counter[str] = Counter()
    spelled: dict[str, str] = {}
    for title in titles:
        clean = re.sub(r"\s+", " ", title or "").strip()[:100]
        if len(clean) < 2:
            continue
        key = clean.lower()
        counts[key] += 1
        spelled.setdefault(key, clean)
    ranked = sorted(counts, key=lambda key: (-counts[key], key))
    return [spelled[key] for key in ranked[:limit]]


def effective_config(db: Session, config: dict[str, Any]) -> dict[str, Any]:
    """The settings a run uses: the source's own searches, then the bench's titles when
    `bench_searches` is on (without repeats, at most MAX_SEARCHES)."""
    if not config.get("bench_searches"):
        return config
    searches: list[str] = []
    for search in [*config.get("keywords", []), *bench_titles(db)]:
        if search.lower() not in {existing.lower() for existing in searches}:
            searches.append(search)
    if not searches:
        raise SourceConfigError(
            "Nothing to search: add searches, or put consultants with a title on the bench."
        )
    return config | {"keywords": searches[:MAX_SEARCHES]}
