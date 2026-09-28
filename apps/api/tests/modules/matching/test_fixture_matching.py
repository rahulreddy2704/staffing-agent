"""The Done-when check on the matching evaluation set, with rules ranking and fake vectors.

The AI-ranked version (real Claude and Voyage calls) is scripts/eval_matching.py.
"""

import uuid

from tests.modules.matching.fixture_set import (
    TARGET,
    create_jobs,
    evaluate,
    load_candidates,
)
from tests.support import signup


def test_the_reviewers_picks_rank_in_the_top_10(client):
    owner = signup(client)
    agency_id, owner_id = uuid.UUID(owner.agency_id), uuid.UUID(owner.user_id)
    keys = load_candidates(agency_id, embed=True)
    report = evaluate(agency_id, create_jobs(agency_id, owner_id), keys)

    lines = [
        f"{job.key} {job.title}: {job.hits}/{len(job.picks)} picks in the top 10, ranks {job.ranks}"
        for job in report.jobs
    ]
    assert len(report.jobs) == 10
    assert all(job.ranker == "rules" for job in report.jobs)
    assert report.recall >= TARGET, "\n".join(lines)
    # Every run is fast without the AI's latency.
    assert all(job.seconds < 5 for job in report.jobs), [job.seconds for job in report.jobs]
