"""Tailoring truthfulness (BS4 Done-when): tailor 20 fixture resumes with real Claude and check
each against its source with an independent checker (tests/modules/preparation/tailoring_eval.py).

    cd apps/api && uv run python ../../scripts/eval_tailoring.py      # needs ANTHROPIC_API_KEY
    options: --out results.json

Each resume is tailored for a requirement that asks for two of its own skills and two it lacks,
so the model is tempted to add skills. About 20 Claude calls. No database is used.

Exits non-zero if any tailored resume contains an invented item, or if the key isn't set.
"""

import argparse
import json
import os
import sys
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
from app.modules.preparation.models import TailoringMode  # noqa: E402
from app.modules.preparation.tailoring import tailor  # noqa: E402
from tests.modules.preparation.tailoring_eval import invented, load_cases  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, help="write the per-resume results as JSON")
    args = parser.parse_args()
    if get_settings().anthropic_api_key is None:
        print("ANTHROPIC_API_KEY isn't set: this check needs real Claude calls.")
        return 2

    results, failures = [], 0
    for case in load_cases():
        result = tailor(case.base, case.focus)
        problems = invented(case, result.content) if result.mode is TailoringMode.AI else []
        reworded = sum(
            1
            for entry in result.content["experience"]
            for bullet in entry["bullets"]
            if bullet["text"] != case.base.piece(bullet["id"]).text
        )
        status = "AI" if result.mode is TailoringMode.AI else f"rules ({result.warning})"
        print(
            f"{case.key}: {status}, {reworded} reworded, {len(result.blocked)} blocked, "
            f"{len(problems)} invented"
        )
        for problem in problems:
            print(f"    {problem}")
        failures += bool(problems) or result.mode is not TailoringMode.AI
        results.append(
            {
                "resume": case.key,
                "mode": result.mode.value,
                "warning": result.warning,
                "reworded": reworded,
                "blocked": result.blocked,
                "invented": problems,
            }
        )
    if args.out:
        args.out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    clean = len(results) - failures
    print(f"\n{clean}/{len(results)} tailored by AI with zero invented items")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
