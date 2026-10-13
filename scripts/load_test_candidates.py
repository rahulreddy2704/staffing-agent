"""Load test: one agency, many candidates, many recruiters searching at once, over HTTP.

Run from apps/api, against a database whose name ends in _test (the seed refuses others):

    export DATABASE_URL=postgresql+psycopg://staffpilot_app:...@127.0.0.1:5432/staffpilot_load_test
    export DATABASE_ADMIN_URL=postgresql+psycopg://staffpilot:...@127.0.0.1:5432/staffpilot_load_test
    uv run python ../../scripts/load_test_candidates.py --candidates 10000 --recruiters 50

It migrates the database, seeds the candidates through the app's own models, invites the
recruiters through the API, starts uvicorn, and runs the searches over HTTP. The rate caps are
raised for the run: every load comes from this one machine, so the per-IP cap would measure the
cap, not the app. A JSON summary is written to --out.

Scale: the 10K default is the scaled run. The 100K run belongs on staging, against its own database.
"""

import argparse
import json
import os
import random
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

API_DIR = Path(__file__).resolve().parents[1] / "apps" / "api"
sys.path.insert(0, str(API_DIR))

for key, value in {
    "ENVIRONMENT": "test",
    "EMAIL_BACKEND": "console",
    "CELERY_TASK_ALWAYS_EAGER": "true",
    "COOKIE_SECURE": "false",
    "WEB_APP_URL": "http://web.test",
    "STORAGE_BACKEND": "local",
    "STORAGE_LOCAL_DIR": tempfile.mkdtemp(prefix="staffpilot-load-storage-"),
    "NEW_AGENCY_RECRUITMENT_ENABLED": "true",
    "INVITE_RESEND_COOLDOWN_SECONDS": "0",
    "INVITE_DAILY_LIMIT": "100000",
    "AUTH_RATE_LIMIT_PER_MINUTE": "1000000",
    "API_RATE_LIMIT_PER_MINUTE": "100000000",
}.items():
    os.environ.setdefault(key, value)

PORT = 8100
BASE = f"http://127.0.0.1:{PORT}/api/v1"
FIRST = ["Asha", "Ben", "Carla", "Dev", "Elena", "Farid", "Grace", "Hiro", "Ines", "Jonah"]
LAST = ["Rao", "Okafor", "Lindqvist", "Nair", "Moreau", "Haddad", "Kim", "Silva", "Brandt"]
SKILLS = ["Python", "Java", "SQL", "AWS", "React", "Kubernetes", "Salesforce", "SAP", "Excel"]


def database_name(url: str) -> str:
    from sqlalchemy.engine import make_url

    return make_url(url).database or ""


def migrate() -> None:
    subprocess.run(["uv", "run", "alembic", "upgrade", "head"], cwd=API_DIR, check=True)


def start_server() -> subprocess.Popen:
    server = subprocess.Popen(
        ["uv", "run", "uvicorn", "app.main:app", "--port", str(PORT), "--workers", "1"],
        cwd=API_DIR,
    )
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{BASE}/health", timeout=2).status_code in (200, 503):
                return server
        except httpx.HTTPError:
            time.sleep(0.5)
    server.kill()
    raise SystemExit("uvicorn did not start")


def seed_candidates(agency_id: uuid.UUID, count: int) -> None:
    from app.core.tenancy import tenant_session
    from app.modules.candidates.models import Candidate, CandidateSource, CandidateStatus

    rng = random.Random(20261012)
    with tenant_session(agency_id) as db:
        for start in range(0, count, 1000):
            batch = []
            for n in range(start, min(start + 1000, count)):
                first, last = rng.choice(FIRST), rng.choice(LAST)
                skills = rng.sample(SKILLS, 3)
                batch.append(
                    Candidate(
                        agency_id=agency_id,
                        full_name=f"{first} {last} {n}",
                        name_key=f"{last.lower()} {first.lower()} {n}",
                        emails=[f"load{n}@loadtest.example.com"],
                        phones=[],
                        skills=skills,
                        source=CandidateSource.CSV_IMPORT,
                        status=CandidateStatus.ACTIVE,
                        edited_fields=[],
                        title=rng.choice(["Engineer", "Analyst", "Consultant", "Architect"]),
                        city=rng.choice(["Dallas", "Austin", "Chicago", "Remote"]),
                        state="TX",
                        country="US",
                        summary=f"Experienced in {', '.join(skills)}.",
                    )
                )
            db.add_all(batch)
            db.commit()


def invite_recruiters(owner_token: str, count: int) -> list[str]:
    headers = {"Authorization": f"Bearer {owner_token}"}
    with httpx.Client(base_url=BASE, timeout=30) as http:
        emails = []
        for n in range(count):
            email = f"recruiter{n}@loadtest.example.com"
            invited = http.post(
                "/invites", json={"email": email, "role": "recruiter"}, headers=headers
            )
            invited.raise_for_status()
            accepted = http.post(
                "/invites/accept",
                json={"token": invited.json()["invite_url"].rsplit("/", 1)[1],
                      "name": f"Recruiter {n}", "password": "load-test-password-1"},
            )  # fmt: skip
            accepted.raise_for_status()
            emails.append(email)
        return emails


def search(token: str, term: str) -> tuple[float, int]:
    started = time.perf_counter()
    try:
        response = httpx.get(
            f"{BASE}/candidates",
            params={"q": term, "limit": 25},
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        )
        status = response.status_code
    except httpx.HTTPError:
        status = 0
    return (time.perf_counter() - started) * 1000, status


def percentile(sorted_values: list[float], fraction: float) -> float:
    return sorted_values[min(len(sorted_values) - 1, int(fraction * len(sorted_values)))]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", type=int, default=10_000)
    parser.add_argument("--recruiters", type=int, default=50)
    parser.add_argument("--searches", type=int, default=20, help="searches per recruiter")
    parser.add_argument("--out", default="load_test_summary.json")
    args = parser.parse_args()

    from app.core.config import get_settings
    from app.core.security import create_access_token
    from app.core.tenancy import tenant_session
    from app.modules.auth.models import User

    name = database_name(get_settings().database_url)
    if not name.endswith("_test"):
        raise SystemExit(f"refusing to seed {name!r}: the database name must end in _test")

    migrate()
    server = start_server()
    try:
        owner = httpx.post(
            f"{BASE}/auth/signup",
            json={"agency_name": "Load Test Staffing", "name": "Load Owner",
                  "email": "owner@loadtest.example.com", "password": "load-test-password-1"},
            timeout=60,
        )  # fmt: skip
        owner.raise_for_status()
        owner_token = owner.cookies["sp_session"]
        agency_id = uuid.UUID(owner.json()["agency"]["id"])

        seeded = time.perf_counter()
        seed_candidates(agency_id, args.candidates)
        seed_seconds = time.perf_counter() - seeded

        invited = time.perf_counter()
        invite_recruiters(owner_token, args.recruiters)
        invite_seconds = time.perf_counter() - invited

        with tenant_session(agency_id) as db:
            users = list(db.query(User).filter(User.role == "recruiter"))
        tokens = [create_access_token(u.id, agency_id)[0] for u in users]

        terms = ["python", "engineer", "sap", "dallas", "kubernetes", "analyst", "remote"]
        jobs = [
            (token, random.choice(terms))
            for token in tokens
            for _ in range(args.searches)
        ]
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.recruiters) as pool:
            results = list(pool.map(lambda job: search(*job), jobs))
        wall = time.perf_counter() - started
    finally:
        server.terminate()
        server.wait(timeout=30)

    latencies = sorted(ms for ms, _ in results)
    statuses: dict[str, int] = {}
    for _, status in results:
        statuses[str(status)] = statuses.get(str(status), 0) + 1
    summary = {
        "candidates": args.candidates,
        "recruiters": len(tokens),
        "searches": len(results),
        "seed_seconds": round(seed_seconds, 1),
        "invite_seconds": round(invite_seconds, 1),
        "wall_seconds": round(wall, 1),
        "requests_per_second": round(len(results) / wall, 1),
        "latency_ms": {
            "p50": round(percentile(latencies, 0.50), 1),
            "p95": round(percentile(latencies, 0.95), 1),
            "p99": round(percentile(latencies, 0.99), 1),
            "max": round(latencies[-1], 1),
            "mean": round(statistics.fmean(latencies), 1),
        },
        "statuses": statuses,
    }
    Path(args.out).write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
