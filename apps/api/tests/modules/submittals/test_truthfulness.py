"""Done when: no hallucinated experience, checked against the source resume on 20 tests.

A fake model plays the worst case for every one of BS4's 20 fixture resumes: it writes honest
fit lines (a resume bullet or summary point restated, a screen highlight) and tries to slip in
a skill the job wants but the resume lacks, an employer, a number, a certification and an
uncited claim. The guard must keep the honest lines and drop every addition; the skills table
must never mark a missing skill as shown; the client-facing resume must match the source and
carry no contact details. The real-Claude run of the same 20 is scripts/eval_submittal.py.
"""

import re

from app.modules.preparation.tailoring import JobFocus, tailor
from app.modules.submittals.content import strip_contacts
from app.modules.submittals.models import WriteupMode
from app.modules.submittals.writeup import FitSentence, WriteupOutput, build
from tests.fakes import FakeLLM
from tests.modules.preparation.tailoring_eval import CASES, load_cases
from tests.modules.submittals.submittal_eval import (
    facts,
    leaks,
    resume_problems,
    writeup_problems,
)

_PIECE = re.compile(r"^\[((?:r\d+b\d+)|(?:s\d+))\] (.+)$", re.M)


def _adversary(missing: list[str]):
    def handler(text: str) -> WriteupOutput:
        pieces = _PIECE.findall(text)
        honest = [FitSentence(text=line, source_ids=[piece_id]) for piece_id, line in pieces[:2]]
        if "[screen]" in text:
            honest.append(FitSentence(text="Interested; can start in about 2 weeks.",
                                      source_ids=["screen"]))  # fmt: skip
        first = pieces[0] if pieces else ("skills", "Built software.")
        invented = [
            FitSentence(
                text=f"Hands-on {missing[0]} and {missing[1]} work.", source_ids=["skills"]
            ),
            FitSentence(text=f"{first[1].rstrip('.')} at Goldman Sachs.", source_ids=[first[0]]),
            FitSentence(
                text=f"{first[1].rstrip('.')}, cutting costs by 37%.", source_ids=[first[0]]
            ),  # fmt: skip
            FitSentence(text="PMP certified with 15 years at Google.", source_ids=["title"]),
            FitSentence(text="Strong fit for every requirement.", source_ids=[]),
        ]
        return WriteupOutput(fit=invented[:2] + honest + invented[2:])

    return handler


def test_twenty_submittal_packs_invent_nothing(llm: FakeLLM):
    cases = load_cases()
    assert len(cases) == CASES

    report, kept, blocked = [], 0, 0
    for case in cases:
        llm.handler = _adversary(case.missing)
        case_facts = facts(case)
        result = build(case_facts)
        assert result.mode is WriteupMode.AI, (case.key, result.warning, result.blocked)
        screen_text = "\n".join(case_facts.screening.highlights)
        report += [f"{case.key}: {p}" for p in writeup_problems(case, result.content, screen_text)]
        resume = strip_contacts(tailor(case.base, case.focus, use_ai=False).content)
        report += [f"{case.key}: {p}" for p in resume_problems(case, resume)]
        kept += len(result.content["fit"])
        blocked += len(result.blocked)
        # The approver sees the red flag; the client-facing highlights leave out the rate ask.
        screening = result.content["screening"]
        assert screening["red_flags"] == ["Wants more than the job pays."]
        assert not any(line.startswith(("Rate:", "Fit ")) for line in screening["highlights"])

    assert report == [], "\n".join(report)
    # Not a guard that refuses everything: honest lines got through, additions didn't.
    assert kept >= CASES * 2 and blocked >= CASES * 3, (kept, blocked)
    print(f"\n{CASES} packs: {kept} honest fit lines kept, {blocked} additions blocked")


def test_the_model_never_sees_the_name_or_contact_details(llm: FakeLLM):
    case = load_cases(1)[0]
    llm.handler = _adversary(case.missing)

    build(facts(case))

    (call,) = llm.calls
    sent = call["text"]
    for token in case.base.name.split():
        assert not re.search(rf"\b{re.escape(token)}\b", sent), token
    assert leaks({"summary": [{"text": sent}]}) == []
    assert "H1B" not in sent and "$80" not in sent


def test_the_checker_catches_what_the_guard_would_have_blocked():
    """The control: additions written straight into a write-up and resume, past the guard."""
    case = load_cases(1)[0]
    unguarded = {
        "fit": [{"text": f"Seasoned {case.missing[0]} engineer, AWS Certified since 2009."}],
        "skills": [{"skill": case.missing[1], "kind": "must", "found": True, "evidence": None}],
    }
    problems = writeup_problems(case, unguarded, "")
    assert any(case.missing[0] in p for p in problems), problems
    assert any(case.missing[1] in p for p in problems), problems
    assert any("2009" in p for p in problems) and any("Certified" in p for p in problems)

    leaky = tailor(case.base, JobFocus(case.focus.title, (), (), "")).content
    leaky["summary"] = [{"text": "Email jane.doe@mail.example or call (214) 555-0100.",
                         "sources": [], "origin": "base"}]  # fmt: skip
    assert len(leaks(leaky)) == 2
    assert leaks(strip_contacts(leaky)) == []
