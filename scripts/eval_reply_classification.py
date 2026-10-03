"""Reply classification accuracy and speed: label the 64 labelled candidate replies in
apps/api/tests/fixtures/outreach/replies.jsonl with real Claude calls (prompt reply_classify).

    make eval-replies                                                          # Docker
    cd apps/api && uv run python ../../scripts/eval_reply_classification.py    # without Docker
    options: --workers 8 (parallel calls), --out results.json

Checks the C4 "Done when" item that needs the real model: replies are classified correctly on a
test set, and quickly enough to show up in the Inbox in under a minute (the webhook stores the
reply at once; this call labels it seconds later in a Celery task).

A reply the AI couldn't label (an API error, so the rules answered instead) counts as wrong.
Needs ANTHROPIC_API_KEY. Makes no database writes. Exits non-zero if fewer than 90% of replies
get the right label, any opt-out is missed, or any call takes 20 seconds or more.
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

API_DIR = next(
    path
    for path in (Path(__file__).resolve().parents[1] / "apps" / "api", Path("/app"))
    if (path / "alembic.ini").exists()
)
FIXTURE = API_DIR / "tests" / "fixtures" / "outreach" / "replies.jsonl"
sys.path.insert(0, str(API_DIR))
os.chdir(API_DIR)
os.environ.setdefault("ENVIRONMENT", "development")

from app.core.config import get_settings  # noqa: E402
from app.modules.outreach.classify import classify  # noqa: E402
from app.modules.outreach.models import LabelSource  # noqa: E402

TARGET_ACCURACY = 0.90
TARGET_SECONDS = 20.0
# The message the candidate is answering, as a first outreach text would read.
OUR_MESSAGE = (
    "Hi Jordan, this is Riley at Acme Staffing. We have a Senior Java Developer role in Dallas, "
    "TX (hybrid) at $70/hr. Interested? Reply STOP to opt out."
)


def run_case(case: dict[str, str]) -> dict[str, Any]:
    started = time.perf_counter()
    result = classify(case["reply"], OUR_MESSAGE)
    seconds = time.perf_counter() - started
    used_ai = result.source is LabelSource.AI
    return {
        "reply": case["reply"],
        "expected": case["label"],
        "got": result.label.value,
        "source": result.source.value,
        "confidence": round(result.confidence, 2),
        "reason": result.reason,
        "seconds": round(seconds, 2),
        "correct": used_ai and result.label.value == case["label"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if get_settings().anthropic_api_key is None:
        print("ANTHROPIC_API_KEY is not set; this eval makes real Claude calls.", file=sys.stderr)
        return 2

    cases = [
        json.loads(line)
        for line in FIXTURE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(run_case, cases))

    correct = sum(r["correct"] for r in results)
    accuracy = correct / len(results)
    by_rules = [r for r in results if r["source"] != LabelSource.AI.value]
    missed_opt_outs = [r for r in results if r["expected"] == "opt_out" and r["got"] != "opt_out"]
    slowest = max(r["seconds"] for r in results)
    confusion = Counter((r["expected"], r["got"]) for r in results if not r["correct"])

    print(f"Replies: {len(results)}  correct: {correct}  accuracy: {accuracy:.1%}")
    print(f"Slowest call: {slowest:.1f} s (target under {TARGET_SECONDS:.0f} s)")
    if by_rules:
        print(f"Labelled by rules because the AI call failed: {len(by_rules)}")
    for (expected, got), count in confusion.most_common():
        print(f"  expected {expected:<15} got {got:<15} x{count}")
    for r in results:
        if not r["correct"]:
            got = f"{r['got']} ({r['source']}, {r['confidence']})"
            print(f"  - {r['reply']!r}: {got} {r['reason']}")
    if args.out:
        args.out.write_text(json.dumps(results, indent=2), encoding="utf-8")

    ok = accuracy >= TARGET_ACCURACY and not missed_opt_outs and slowest < TARGET_SECONDS
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
