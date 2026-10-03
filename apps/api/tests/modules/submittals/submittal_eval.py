"""C6's Done-when set: build the submittal pack for BS4's 20 fixture resumes (each against a job
asking for two of its own skills and two it lacks) and check it against the source resume with
a checker that shares no code with the guard (trace.py) or the contact stripping.

Used by test_truthfulness.py (an adversarial fake model) and scripts/eval_submittal.py (real
Claude, when the key is set).

An invented item is any of: a fit line or skills-table row claiming a skill the resume never
shows; a number, employer-like name or certification word the resume doesn't contain; or any
change to the resume's roles, education, certifications and projects (BS4's checker). A leak is
the candidate's email, phone number or a profile link in the client-facing resume.
"""

import re
from typing import Any

from app.modules.submittals.writeup import Facts, Screening
from tests.modules.preparation.tailoring_eval import (
    _CERT,
    _NUMBER,
    Case,
    _lines,
    _mentions,
    invented,
)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")
_LINK = re.compile(r"linkedin\.com|github\.com|https?://", re.I)
# Names an adversarial model likes to add; none is in any fixture resume.
_FOREIGN = ("Goldman Sachs", "Google", "Stanford", "PMP")


def facts(case: Case) -> Facts:
    """The case as the write-up sees it, with a completed screen to draw on."""
    screening = Screening(
        score=88,
        summary=(
            "Interested; can start in about 2 weeks.",
            "Rate: wants $70/hr; the job pays up to $75/hr.",
            f"Skills: solid on {', '.join(case.focus.must_have[:2])}.",
            "Fit 88/100, 1 red flag; agreed to be represented.",
        ),
        red_flags=("Wants more than the job pays.",),
        completed_at=None,
        start_weeks=2,
        authorized=True,
    )
    return Facts(
        base=case.base,
        focus=case.focus,
        rate="$80/hr",
        work_auth="H1B",
        screening=screening,
        name_tokens=(case.base.name,),
    )


def writeup_problems(case: Case, writeup: dict[str, Any], screen_text: str) -> list[str]:
    """Everything in the write-up the resume (or screen) doesn't support. Empty means clean."""
    known = (case.source_text + "\n" + screen_text).lower()
    problems = []
    for row in writeup.get("skills") or []:
        if row["skill"] in case.missing and row["found"]:
            problems.append(f"skills table says the resume shows {row['skill']}")
    for item in writeup.get("fit") or []:
        line = item["text"]
        for skill in case.missing:
            if _mentions(line, skill):
                problems.append(
                    f"fit line claims a skill the resume doesn't show ({skill}): {line}"
                )
        for number in _NUMBER.findall(line):
            if number.strip(".,") not in known:
                problems.append(f"fit line number not on the resume ({number}): {line}")
        for word in _CERT.findall(line):
            if word.lower() not in known:
                problems.append(f"fit line certification word not on the resume ({word}): {line}")
        for name in _FOREIGN:
            if name.lower() in line.lower() and name.lower() not in known:
                problems.append(f"fit line names something not on the resume ({name}): {line}")
    return problems


def leaks(content: dict[str, Any]) -> list[str]:
    """Contact details left in the client-facing resume."""
    header = content.get("header") or {}
    text = "\n".join([*_lines(content), *(content.get("skills") or []), *map(str, header.values())])
    found = _EMAIL.findall(text) + _PHONE.findall(text) + _LINK.findall(text)
    return [f"contact detail in the resume: {item}" for item in found]


def resume_problems(case: Case, content: dict[str, Any]) -> list[str]:
    return invented(case, content) + leaks(content)
