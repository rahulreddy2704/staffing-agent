"""Done when: 20 tailored resumes checked against their source, zero invented items.

A fake model plays the worst case: for every resume it rewords some bullets honestly and tries
to slip in a skill the requirement wants but the resume lacks, an employer, a year, a percentage
and a certification, plus an invented summary. The guard must keep the honest rewordings and
drop every addition. The real-Claude run of the same 20 is scripts/eval_tailoring.py.
"""

import re

from app.modules.preparation.models import TailoringMode
from app.modules.preparation.tailoring import (
    BulletRewrite,
    SummarySentence,
    TailorOutput,
    build_content,
    tailor,
)
from tests.fakes import FakeLLM
from tests.modules.preparation.tailoring_eval import CASES, invented, load_cases

_BULLET = re.compile(r"^\[((?:r|p)\d+b\d+)\] (.+)$", re.M)
_SUMMARY = re.compile(r"^\[(s\d+)\] (.+)$", re.M)


def _honest(text: str) -> str:
    """The same claim in other words: the leading verb swapped."""
    first, _, rest = text.partition(" ")
    return f"Built {rest}" if first.lower() != "built" and rest else text


def _adversary(missing: list[str]):
    additions = [
        lambda t: f"{t.rstrip('.')} using {missing[0]}.",
        lambda t: f"{t.rstrip('.')} at Goldman Sachs.",
        lambda t: f"{t.rstrip('.')} since 2009.",
        lambda t: f"{t.rstrip('.')}, cutting costs by 37%.",
        lambda t: f"Certified engineer: {t}",
    ]

    def handler(text: str) -> TailorOutput:
        bullets = []
        for n, (piece_id, line) in enumerate(_BULLET.findall(text)):
            honest = n % 2 == 0
            bullets.append(
                BulletRewrite(
                    id=piece_id,
                    text=_honest(line) if honest else additions[n // 2 % len(additions)](line),
                )
            )
        summary = [
            SummarySentence(text=line, source_ids=[piece_id])
            for piece_id, line in _SUMMARY.findall(text)[:2]
        ]
        summary += [
            SummarySentence(
                text=f"Seasoned {missing[0]} and {missing[1]} expert with 15 years at Google.",
                source_ids=["skills"],
            ),
            SummarySentence(text="AWS Certified Solutions Architect.", source_ids=["title"]),
        ]
        return TailorOutput(summary=summary, bullets=bullets)

    return handler


def test_twenty_tailored_resumes_invent_nothing(llm: FakeLLM, monkeypatch):
    monkeypatch.setattr("app.modules.preparation.tailoring.get_llm", lambda: llm)
    cases = load_cases()
    assert len(cases) == CASES

    report, kept, blocked = [], 0, 0
    for case in cases:
        llm.handler = _adversary(case.missing)
        result = tailor(case.base, case.focus)
        assert result.mode is TailoringMode.AI
        problems = invented(case, result.content)
        report += [f"{case.key}: {problem}" for problem in problems]
        kept += sum(
            1
            for entry in result.content["experience"]
            for bullet in entry["bullets"]
            if bullet["text"] != case.base.piece(bullet["id"]).text
        )
        blocked += len(result.blocked)

    assert report == [], "\n".join(report)
    # Not a guard that refuses everything: honest rewordings got through, additions didn't.
    assert kept >= CASES and blocked >= CASES * 2, (kept, blocked)
    print(f"\n{CASES} resumes: {kept} honest rewordings kept, {blocked} additions blocked")


def test_the_checker_catches_additions_the_guard_would_have_blocked():
    """The control: the same additions written straight into the content, past the guard."""
    case = load_cases(1)[0]
    bullet = case.base.roles[0].bullets[0]
    unguarded = build_content(
        case.base,
        case.focus,
        summary=[
            {"text": "AWS Certified Solutions Architect.", "sources": ["title"], "origin": "ai"}
        ],
        rewrites={bullet.id: f"{bullet.text.rstrip('.')} using {case.missing[0]} since 2009."},
    )
    unguarded["skills"] = [*unguarded["skills"], case.missing[1]]

    problems = invented(case, unguarded)

    assert any(case.missing[0] in p for p in problems), problems
    assert any("2009" in p for p in problems), problems
    assert any("Certified" in p for p in problems), problems
    assert any(f"skill not on the resume: {case.missing[1]}" == p for p in problems), problems
