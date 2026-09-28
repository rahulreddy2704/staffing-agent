"""Resume parsing accuracy: upload the 50 fixture resumes through the real pipeline (API upload,
text extraction, Claude, grounding, duplicate detection) and score every field against
apps/api/tests/fixtures/resumes/ground_truth.json.

    make eval-parsing                                                    # Docker
    cd apps/api && uv run python ../../scripts/eval_resume_parsing.py     # without Docker
    options: --workers 8 (parallel parses), --out results.json

Needs ANTHROPIC_API_KEY (real calls, roughly 50 requests). Runs against a throwaway
`<db>_eval` database, recreated each run; your dev data is untouched. Embeddings are skipped.
Exits non-zero if overall field accuracy is below 90%, or if any two people were merged.
"""

import argparse
import json
import os
import re
import sys
import tempfile
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# The repo layout, or the api container's (/app) when run with `make eval-parsing`.
API_DIR = next(
    path
    for path in (Path(__file__).resolve().parents[1] / "apps" / "api", Path("/app"))
    if (path / "alembic.ini").exists()
)
FIXTURES = API_DIR / "tests" / "fixtures" / "resumes"
sys.path.insert(0, str(API_DIR))
os.chdir(API_DIR)  # the app reads .env from apps/api and the repo root

os.environ.setdefault("ENVIRONMENT", "development")
os.environ["CELERY_TASK_ALWAYS_EAGER"] = "false"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["STORAGE_LOCAL_DIR"] = tempfile.mkdtemp(prefix="staffpilot-eval-")

from sqlalchemy import create_engine, func, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.config import Settings, get_settings  # noqa: E402

TARGET = 0.90
PASSWORD = "eval-password-1234"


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


# --- Scoring ---------------------------------------------------------------------------------


def squash(value: Any) -> str:
    from app.modules.candidates.normalize import ascii_fold

    return re.sub(r"[^a-z0-9]", "", ascii_fold(str(value or "")).lower())


def f1(expected: set[str], actual: set[str]) -> float:
    if not expected and not actual:
        return 1.0
    hits = len(expected & actual)
    if not hits:
        return 0.0
    precision, recall = hits / len(actual), hits / len(expected)
    return 2 * precision * recall / (precision + recall)


def truth_years(truth: dict[str, Any]) -> Any:
    from app.modules.candidates.parsing import ParsedJob, years_of_experience

    jobs = [
        ParsedJob(
            title=j["title"],
            company=j["company"],
            location=None,
            start_date=j["start"],
            end_date=j["end"],
            is_current=j["end"] is None,
        )
        for j in truth["work_history"]
    ]
    return years_of_experience(jobs, datetime.now(UTC).date())


def score(
    truth: dict[str, Any], candidate: dict[str, Any], parsed: dict[str, Any]
) -> dict[str, bool]:
    from app.modules.candidates import normalize

    jobs_true = truth["work_history"]
    jobs_parsed = parsed.get("work_history") or []
    roles_true = {(squash(j["company"]), squash(j["title"])) for j in jobs_true}
    roles_parsed = {(squash(j.get("company")), squash(j.get("title"))) for j in jobs_parsed}
    dates_true = {
        (squash(j["company"]), squash(j["title"]), j["start"], j["end"]) for j in jobs_true
    }
    dates_parsed = {
        (squash(j.get("company")), squash(j.get("title")), j.get("start_date"), j.get("end_date"))
        for j in jobs_parsed
    }
    years_true = truth_years(truth)
    years = candidate.get("years_experience")
    return {
        "full_name": sorted(normalize.name_tokens(truth["full_name"]))
        == sorted(normalize.name_tokens(candidate["full_name"])),
        "emails": set(normalize.normalize_emails(truth["emails"])) == set(candidate["emails"]),
        "phones": set(truth["phones"]) == set(candidate["phones"]),
        "linkedin_url": truth["linkedin_url"] == candidate["linkedin_url"],
        "title": squash(truth["title"]) == squash(candidate["title"]),
        "city": squash(truth["city"]) == squash(candidate["city"]),
        "state": normalize.normalize_state(truth["state"]) == candidate["state"],
        "work_authorization": truth["work_authorization"] == candidate["work_authorization"],
        "skills": f1({squash(s) for s in truth["skills"]}, {squash(s) for s in candidate["skills"]})
        >= 0.8,
        "work_history.roles": roles_true == roles_parsed,
        "work_history.dates": dates_true == dates_parsed,
        "years_experience": (years_true is None and years is None)
        or (
            years_true is not None
            and years is not None
            and abs(float(years) - float(years_true)) <= 1.0
        ),
        "education": {squash(e["institution"]) for e in truth["education"]}
        == {squash(e.get("institution")) for e in parsed.get("education") or []},
        "certifications": {squash(c["name"]) for c in truth["certifications"]}
        == {squash(c.get("name")) for c in parsed.get("certifications") or []},
    }


# --- Run -------------------------------------------------------------------------------------


def run(workers: int) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from app import models  # noqa: F401
    from app.core.tenancy import tenant_session
    from app.main import create_app
    from app.modules.candidates import resumes, tasks
    from app.modules.candidates.models import Candidate, CandidateResume

    queued: list[str] = []
    tasks.parse_resume.delay = lambda agency_id, resume_id: queued.append(resume_id)
    tasks.embed_candidates.delay = lambda *args: None

    truth = json.loads((FIXTURES / "ground_truth.json").read_text(encoding="utf-8"))
    client = TestClient(create_app())
    signup = client.post(
        "/api/v1/auth/signup",
        json={
            "agency_name": "Eval Staffing",
            "name": "Eval Owner",
            "email": f"eval-{uuid.uuid4().hex[:8]}@example.com",
            "password": PASSWORD,
        },
    )
    signup.raise_for_status()
    agency_id = uuid.UUID(signup.json()["agency"]["id"])
    headers = {"Authorization": f"Bearer {signup.cookies['sp_session']}"}

    started = time.perf_counter()
    import_id: str | None = None
    for start in range(0, len(truth), 10):
        batch = truth[start : start + 10]
        files = [("files", (t["file"], (FIXTURES / t["file"]).read_bytes())) for t in batch]
        response = client.post(
            "/api/v1/candidate-imports/resumes",
            files=files,
            data={"import_id": import_id} if import_id else None,
            headers=headers,
        )
        response.raise_for_status()
        body = response.json()
        assert not body["rejected"], body["rejected"]
        import_id = body["candidate_import"]["id"]
    print(f"uploaded {len(truth)} resumes in import {import_id}; parsing with {workers} workers")

    def parse(resume_id: str) -> None:
        resumes.process_resume(agency_id, uuid.UUID(resume_id))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _ in pool.map(parse, queued):
            pass
    elapsed = time.perf_counter() - started

    with tenant_session(agency_id) as db:
        rows = db.execute(
            select(CandidateResume, Candidate).outerjoin(
                Candidate, Candidate.id == CandidateResume.candidate_id
            )
        ).all()
        by_file = {}
        for resume, candidate in rows:
            by_file[resume.filename] = {
                "status": resume.status.value,
                "error": resume.error_message,
                "match_reason": resume.match_reason.value if resume.match_reason else None,
                "parsed": resume.parsed_json or {},
                "candidate": None
                if candidate is None
                else {
                    "id": str(candidate.id),
                    "full_name": candidate.full_name,
                    "emails": candidate.emails,
                    "phones": candidate.phones,
                    "linkedin_url": candidate.linkedin_url,
                    "title": candidate.title,
                    "city": candidate.city,
                    "state": candidate.state,
                    "work_authorization": candidate.work_authorization.value
                    if candidate.work_authorization
                    else None,
                    "skills": candidate.skills,
                    "years_experience": candidate.years_experience,
                },
            }
        candidate_count = db.scalar(select(func.count()).select_from(Candidate))

    per_field: dict[str, list[bool]] = defaultdict(list)
    misses: dict[str, list[str]] = {}
    failures: dict[str, str] = {}
    for t in truth:
        result = by_file.get(t["file"])
        if result is None or result["status"] != "parsed" or result["candidate"] is None:
            failures[t["file"]] = (result or {}).get("error") or (result or {}).get(
                "status", "missing"
            )
            for field in score(t, _empty(), {}):
                per_field[field].append(False)
            continue
        checks = score(t, result["candidate"], result["parsed"])
        for field, ok in checks.items():
            per_field[field].append(ok)
        missed = [field for field, ok in checks.items() if not ok]
        if missed:
            misses[t["file"]] = missed
    total = sum(len(v) for v in per_field.values())
    correct = sum(sum(v) for v in per_field.values())
    return {
        "resumes": len(truth),
        "parsed": sum(1 for r in by_file.values() if r["status"] == "parsed"),
        "failed": failures,
        "candidates": candidate_count,
        "merged": sorted(f for f, r in by_file.items() if r["match_reason"]),
        "seconds": round(elapsed, 1),
        "overall": correct / total if total else 0.0,
        "checks": total,
        "per_field": {field: sum(v) / len(v) for field, v in per_field.items()},
        "misses": misses,
        "details": by_file,
    }


def _empty() -> dict[str, Any]:
    return {
        "full_name": "",
        "emails": [],
        "phones": [],
        "linkedin_url": "?",
        "title": "?",
        "city": "?",
        "state": "?",
        "work_authorization": "?",
        "skills": [],
        "years_experience": -99,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--out", type=Path, help="write the full results as JSON")
    args = parser.parse_args()

    if get_settings().anthropic_api_key is None:
        print("ANTHROPIC_API_KEY is not set; this eval makes real Claude calls.", file=sys.stderr)
        return 2
    prepare_database()
    results = run(args.workers)

    print(f"\nParsed {results['parsed']}/{results['resumes']} resumes in {results['seconds']}s")
    print(f"Candidates created: {results['candidates']} (distinct people: {results['resumes']})")
    if results["merged"]:
        print(f"Wrongly merged into another candidate: {', '.join(results['merged'])}")
    for file, error in results["failed"].items():
        print(f"FAILED {file}: {error}")
    print("\nField accuracy")
    for field, accuracy in sorted(results["per_field"].items(), key=lambda kv: kv[1]):
        print(f"  {field:22} {accuracy:6.1%}")
    overall, checks = results["overall"], results["checks"]
    print(f"\nOverall: {overall:.1%} of {checks} field checks (target {TARGET:.0%})")
    if results["misses"]:
        print("\nMisses by resume:")
        for file, fields in sorted(results["misses"].items()):
            print(f"  {file}: {', '.join(fields)}")
    if args.out:
        args.out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
        print(f"\nFull results: {args.out}")
    ok = (
        results["overall"] >= TARGET
        and not results["merged"]
        and results["candidates"] == results["resumes"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
