"""Matching quality: load the evaluation set (apps/api/tests/fixtures/matching: 10 jobs, 220
candidates, a reviewer's top 5 per job), run matching on every job through the real pipeline,
and count how many of the 50 picks land in the system's top 10.

    make eval-matching                                               # Docker
    cd apps/api && uv run python ../../scripts/eval_matching.py      # without Docker
    options: --rules (rank by rules even with a key), --no-vectors, --out results.json

With ANTHROPIC_API_KEY the AI reranks (about 60 Claude calls); with VOYAGE_API_KEY candidates
and jobs are embedded (a few Voyage calls). Without them it measures the rules ranking and
keyword search, which is what the product falls back to. Runs against a throwaway
`<db>_eval` database, recreated each run; your dev data is untouched.

Exits non-zero if fewer than 70% of the picks are in the top 10, or (when the AI ranked) if a
run took 10 seconds or more.
"""

import argparse
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

# The repo layout, or the api container's (/app) when run with `make eval-matching`.
API_DIR = next(
    path
    for path in (Path(__file__).resolve().parents[1] / "apps" / "api", Path("/app"))
    if (path / "alembic.ini").exists()
)
sys.path.insert(0, str(API_DIR))
os.chdir(API_DIR)  # the app reads .env from apps/api and the repo root

os.environ.setdefault("ENVIRONMENT", "development")
# Activation runs matching inline, so each job's results are ready when it returns.
os.environ["CELERY_TASK_ALWAYS_EAGER"] = "true"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["STORAGE_LOCAL_DIR"] = tempfile.mkdtemp(prefix="staffpilot-eval-")

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.config import Settings, get_settings  # noqa: E402

TIME_BUDGET_SECONDS = 10.0
# A run whose job embedding was rate limited falls back to keyword search; re-run it.
VECTOR_RERUNS = 5
VECTOR_WAIT_SECONDS = 20


def rerun_without_vectors(agency_id, owner_id, job_ids) -> None:
    """Re-run matching for jobs whose latest run had no vector search (Voyage rate limits)."""
    import time

    from app.core.security import Role
    from app.core.tenancy import TenantContext, tenant_session
    from app.modules.matching import service as matching

    for _ in range(VECTOR_RERUNS):
        with tenant_session(agency_id) as db:
            missing = [
                job_id
                for job_id in job_ids.values()
                if not (run := matching.latest_run(db, job_id)) or not run.used_embeddings
            ]
        if not missing:
            return
        wait = VECTOR_WAIT_SECONDS
        print(f"{len(missing)} runs had no vector search (rate limited); retrying in {wait}s")
        time.sleep(wait)
        for job_id in missing:
            with tenant_session(agency_id) as db:
                tenant = TenantContext(
                    db=db, agency_id=agency_id, user_id=owner_id, role=Role.OWNER
                )
                matching.request_run(tenant, job_id)


def _eval_url(url: str) -> str:
    parsed = make_url(url)
    return parsed.set(database=f"{parsed.database or 'staffpilot'}_eval").render_as_string(
        hide_password=False
    )


def prepare_database() -> None:
    base = Settings()
    os.environ["DATABASE_URL"] = _eval_url(base.database_url)
    os.environ["DATABASE_ADMIN_URL"] = _eval_url(base.database_admin_url)
    get_settings.cache_clear()
    admin = make_url(os.environ["DATABASE_ADMIN_URL"])
    server = create_engine(
        admin.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    with server.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{admin.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{admin.database}"'))
    server.dispose()

    from alembic import command
    from alembic.config import Config

    config = Config(str(API_DIR / "alembic.ini"))
    config.attributes["database_url"] = os.environ["DATABASE_ADMIN_URL"]
    config.attributes["skip_logging_config"] = True
    command.upgrade(config, "head")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--rules", action="store_true", help="rank by rules even with a key")
    parser.add_argument("--no-vectors", action="store_true", help="skip embeddings")
    parser.add_argument("--out", type=Path, help="write the full results as JSON")
    args = parser.parse_args()

    prepare_database()
    from app import models  # noqa: F401
    from app.ai.llm import LLMNotConfiguredError
    from app.modules.auth import service
    from app.modules.auth.schemas import SignupIn
    from tests.modules.matching import fixture_set

    settings = get_settings()
    use_ai = settings.anthropic_api_key is not None and not args.rules
    use_vectors = settings.voyage_api_key is not None and not args.no_vectors
    if not use_ai:
        import app.modules.matching.rerank as rerank

        def no_ai() -> None:
            raise LLMNotConfiguredError("rules only")

        rerank.get_llm = no_ai  # type: ignore[assignment]
    if not use_vectors:
        import app.modules.candidates.embedding as candidate_embedding
        import app.modules.matching.pipeline as pipeline

        candidate_embedding.get_embedder = lambda: None  # type: ignore[assignment]
        pipeline.get_embedder = lambda: None  # type: ignore[assignment]

    session = service.signup(
        SignupIn(
            agency_name="Matching Eval",
            name="Eval Owner",
            email=f"eval-{uuid.uuid4().hex[:8]}@example.com",
            password="eval-password-1234",
        )
    )
    agency_id, owner_id = session.agency.id, session.user.id
    print(
        f"Ranking: {'AI' if use_ai else 'rules'}; "
        f"retrieval: {'vectors + keywords' if use_vectors else 'keywords'}"
    )
    keys = fixture_set.load_candidates(agency_id, embed=use_vectors)
    job_ids = fixture_set.create_jobs(agency_id, owner_id)
    if use_vectors:
        rerun_without_vectors(agency_id, owner_id, job_ids)
    report = fixture_set.evaluate(agency_id, job_ids, keys)

    print(
        f"\n{'job':4} {'title':30} {'eligible':>8} {'picks in top 10':>16} {'secs':>6}  pick ranks"
    )
    for job in report.jobs:
        ranks = ", ".join(f"{p}:{r or '-'}" for p, r in job.ranks.items())
        print(
            f"{job.key:4} {job.title[:30]:30} {job.eligible:8} {job.hits:>13}/{len(job.picks)}"
            f" {job.seconds:6.1f}  {ranks}"
        )
        if job.warning:
            print(f"     warning: {job.warning}")
    remote = [j for j in report.jobs if j.remote]
    onsite = [j for j in report.jobs if not j.remote]
    for label, group in (("Remote jobs", remote), ("Onsite and hybrid jobs", onsite)):
        hits, picks = sum(j.hits for j in group), sum(len(j.picks) for j in group)
        print(f"{label}: {hits}/{picks} picks in the top 10")
    top5 = sum(job.top5_overlap for job in report.jobs)
    print(f"Picks in the top 5: {top5}/{report.picks}")
    print(
        f"\nOverall: {report.hits}/{report.picks} picks in the top 10 = {report.recall:.0%}"
        f" (target {fixture_set.TARGET:.0%})"
    )
    slowest = max(job.seconds for job in report.jobs)
    print(f"Slowest run: {slowest:.1f}s (goal: under {TIME_BUDGET_SECONDS:.0f}s)")
    if args.out:
        args.out.write_text(json.dumps(report.as_json(), indent=2, default=str), encoding="utf-8")
        print(f"Full results: {args.out}")
    ok = report.recall >= fixture_set.TARGET and (not use_ai or slowest < TIME_BUDGET_SECONDS)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
