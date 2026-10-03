"""Submittal truthfulness (C6 Done-when): build the write-up for 20 fixture resumes with real
Claude and check each, and its client-facing resume, against the source with an independent
checker (tests/modules/submittals/submittal_eval.py).

    cd apps/api && uv run python ../../scripts/eval_submittal.py      # needs ANTHROPIC_API_KEY
    options: --out results.json

Each resume is matched to a job that asks for two of its own skills and two it lacks, so the
model is tempted to add skills. About 20 Claude calls, each timed (the pack must build in under
30 seconds). No database is used.

Exits non-zero if any pack contains an invented item or a contact detail, falls back to rules,
takes 30 seconds or more, or if the key isn't set.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

# The repo layout, or the api container's (/app).
API_DIR = next(
    path
    for path in (Path(__file__).resolve().parents[1] / "apps" / "api", Path("/app"))
    if (path / "alembic.ini").exists()
)
sys.path.insert(0, str(API_DIR))
os.chdir(API_DIR)  # the app reads .env from apps/api and the repo root
os.environ.setdefault("ENVIRONMENT", "development")

from app.core.config import get_settings  # noqa: E402
from app.modules.preparation.tailoring import tailor  # noqa: E402
from app.modules.submittals.content import strip_contacts  # noqa: E402
from app.modules.submittals.models import WriteupMode  # noqa: E402
from app.modules.submittals.writeup import build  # noqa: E402
from tests.modules.preparation.tailoring_eval import load_cases  # noqa: E402
from tests.modules.submittals.submittal_eval import (  # noqa: E402
    facts,
    resume_problems,
    writeup_problems,
)

LIMIT_SECONDS = 30


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, help="write the per-resume results as JSON")
    args = parser.parse_args()
    if get_settings().anthropic_api_key is None:
        print("ANTHROPIC_API_KEY isn't set: this check needs real Claude calls.")
        return 2

    results, failures = [], 0
    for case in load_cases():
        case_facts = facts(case)
        started = time.perf_counter()
        result = build(case_facts)
        resume = strip_contacts(tailor(case.base, case.focus, use_ai=False).content)
        seconds = time.perf_counter() - started
        screen = "\n".join(case_facts.screening.highlights) if case_facts.screening else ""
        problems = writeup_problems(case, result.content, screen) + resume_problems(case, resume)
        status = "AI" if result.mode is WriteupMode.AI else f"rules ({result.warning})"
        print(
            f"{case.key}: {status}, {len(result.content['fit'])} fit lines, "
            f"{len(result.blocked)} blocked, {len(problems)} invented, {seconds:.1f}s"
        )
        for problem in problems:
            print(f"    {problem}")
        failures += bool(problems) or result.mode is not WriteupMode.AI or seconds >= LIMIT_SECONDS
        results.append(
            {
                "resume": case.key,
                "mode": result.mode.value,
                "warning": result.warning,
                "seconds": round(seconds, 2),
                "fit": result.content["fit"],
                "blocked": result.blocked,
                "invented": problems,
            }
        )
    if args.out:
        args.out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    clean = len(results) - failures
    print(f"\n{clean}/{len(results)} packs by AI, under {LIMIT_SECONDS}s, with zero invented items")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
