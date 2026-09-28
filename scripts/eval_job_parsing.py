"""Job order parsing accuracy and speed: parse the 20 fixture job orders in
apps/api/tests/fixtures/jobs with real Claude calls and compare with ground_truth.json.

    make eval-jobs                                                   # Docker
    cd apps/api && uv run python ../../scripts/eval_job_parsing.py   # without Docker
    options: --workers 5 (parallel parses), --out results.json

Checks the C2 "Done when" items that need the real model:
- parsed must-haves match the human review: per job, the must-have list matches when every
  required skill is found and nothing else is claimed as required (see skills_match());
- a pasted job description becomes a structured job in under 15 seconds (parse latency).

Emails go through the same text building as the webhook (subject, sender, body, attachment
text). Needs ANTHROPIC_API_KEY. Makes no database writes. Exits non-zero if fewer than 90% of
jobs match on must-haves, or any parse takes 15 seconds or more.
"""

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

API_DIR = next(
    path
    for path in (Path(__file__).resolve().parents[1] / "apps" / "api", Path("/app"))
    if (path / "alembic.ini").exists()
)
FIXTURES = API_DIR / "tests" / "fixtures" / "jobs"
sys.path.insert(0, str(API_DIR))
os.chdir(API_DIR)
os.environ.setdefault("ENVIRONMENT", "development")

from app.ai.grounding import squash  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.modules.integrations.inbound_email import InboundAttachment, parse_sendgrid  # noqa: E402
from app.modules.jobs import intake, parsing  # noqa: E402

TARGET_MATCH = 0.90
TARGET_SECONDS = 15.0


def fixture_text(truth: dict[str, Any]) -> str:
    path = FIXTURES / truth["file"]
    if truth["kind"] == "paste":
        return path.read_text(encoding="utf-8")
    fields = json.loads(path.read_text(encoding="utf-8").replace("<TOKEN>", "0" * 32))
    attachment = fields.pop("_attachment_file", None)
    email = parse_sendgrid(fields, {})
    if attachment:
        info = json.loads(fields["attachment-info"])["attachment1"]
        data = (FIXTURES / attachment).read_bytes()
        email.attachments.append(InboundAttachment(info["filename"], info["type"], data))
    attached, _ = intake.attachment_text(email)
    return intake.description(email, attached)


def _contains(a: str, b: str) -> bool:
    """One skill names the other: "RN license" ~ "Active Georgia RN license"."""
    a, b = squash(a), squash(b)
    return bool(a and b) and (a in b or b in a)


def skills_match(expected: list[str], parsed: list[str]) -> tuple[bool, list[str], list[str]]:
    """One-to-one matching. Returns (match, missing, extra)."""
    remaining = list(parsed)
    missing = []
    for skill in expected:
        # Prefer an exact match, so "SQL" doesn't pair with "SQL Server Reporting Services".
        hit = next((p for p in remaining if squash(p) == squash(skill)), None)
        hit = hit or next((p for p in remaining if _contains(p, skill)), None)
        if hit is None:
            missing.append(skill)
        else:
            remaining.remove(hit)
    return not missing and not remaining, missing, remaining


def evaluate(truth: dict[str, Any]) -> dict[str, Any]:
    text = fixture_text(truth)
    started = time.perf_counter()
    try:
        result = parsing.call_llm(text)
    except Exception as exc:  # report every failure instead of stopping the run
        return {"file": truth["file"], "error": f"{type(exc).__name__}: {exc}", "seconds": None}
    seconds = time.perf_counter() - started
    job = result.job
    fields = parsing.job_fields(job)
    must_ok, missing, extra = skills_match(truth["must_have_skills"], fields["must_have_skills"])
    nice_ok, nice_missing, nice_extra = skills_match(
        truth["nice_to_have_skills"], fields["nice_to_have_skills"]
    )
    checks = {
        "must_have_skills": must_ok,
        "nice_to_have_skills": nice_ok,
        "title": squash(job.title or "") == squash(truth["title"]),
        "client_name": squash(job.client_name or "") == squash(truth["client_name"] or ""),
        "remote_type": job.remote_type == truth["remote_type"],
        "employment_type": job.employment_type == truth["employment_type"],
        "location": (fields["city"] or None, fields["state"] or None)
        == (truth["city"], truth["state"]),
        "work_auth_allowed": sorted(fields["work_auth_allowed"])
        == sorted(truth["work_auth_allowed"]),
        "rates": all(
            (float(fields[name]) if fields[name] is not None else None)
            == (float(truth[name]) if truth[name] is not None else None)
            for name in ("bill_rate", "pay_rate_min", "pay_rate_max")
        ),
        "c2c_allowed": job.c2c_allowed == truth["c2c_allowed"],
    }
    return {
        "file": truth["file"],
        "seconds": round(seconds, 1),
        "checks": checks,
        "must_missing": missing,
        "must_extra": extra,
        "nice_missing": nice_missing,
        "nice_extra": nice_extra,
        "dropped": result.dropped,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--out", type=Path, help="write the full results as JSON")
    args = parser.parse_args()
    if get_settings().anthropic_api_key is None:
        print("ANTHROPIC_API_KEY is not set; this eval makes real Claude calls.", file=sys.stderr)
        return 2

    truths = json.loads((FIXTURES / "ground_truth.json").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(evaluate, truths))

    failed = [r for r in results if "error" in r]
    scored = [r for r in results if "error" not in r]
    fields = list(scored[0]["checks"]) if scored else []
    print(f"Parsed {len(scored)}/{len(results)} job orders")
    for r in failed:
        print(f"FAILED {r['file']}: {r['error']}")
    print("\nField accuracy (share of jobs)")
    for field in fields:
        share = sum(r["checks"][field] for r in scored) / len(results)
        print(f"  {field:20} {share:6.1%}")
    must_share = sum(r["checks"]["must_have_skills"] for r in scored) / len(results)
    times = sorted(r["seconds"] for r in scored)
    slowest = times[-1] if times else None
    print(
        f"\nMust-haves match the human review: {must_share:.0%} of jobs (target {TARGET_MATCH:.0%})"
    )
    if times:
        median = times[len(times) // 2]
        print(
            f"Parse time: median {median}s, slowest {slowest}s (target under {TARGET_SECONDS:.0f}s)"
        )
    for r in scored:
        if not r["checks"]["must_have_skills"]:
            print(f"  {r['file']}: missing {r['must_missing']}, extra {r['must_extra']}")
    if args.out:
        args.out.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"\nFull results: {args.out}")
    ok = (
        not failed
        and must_share >= TARGET_MATCH
        and slowest is not None
        and slowest < TARGET_SECONDS
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
