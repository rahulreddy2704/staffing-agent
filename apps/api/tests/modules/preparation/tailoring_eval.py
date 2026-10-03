"""BS4's Done-when set: tailor 20 resumes, then check each against its source with a checker that
shares no code with the tailoring guard (trace.py), so the guard isn't grading itself.

The 20 resumes are the first 20 C1 fixture resumes (tests/fixtures/resumes, PDF and DOCX), each
against a requirement asking for two of its own skills plus two it doesn't have: the tempting
case, where a model is most likely to "add" a skill. Used by test_tailoring_eval.py (an
adversarial fake model) and scripts/eval_tailoring.py (real Claude, when the key is set).

An invented item is any of: a skill, employer, title, date, certification, degree or project that
isn't in the base resume; a number the base resume doesn't contain; a skill the requirement asks
for that the resume never shows; a certification or licence word the resume doesn't use.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.modules.candidates import extract
from app.modules.preparation.sections import BaseResume, read_base_resume
from app.modules.preparation.tailoring import JobFocus

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "resumes"
CASES = 20
# Skills a requirement may ask for that a consultant may lack (two per case are tempting).
TEMPTING = [
    "Kubernetes", "Terraform", "Salesforce", "SAP HANA", "Snowflake", "Rust", "Golang",
    "Tableau", "Kafka", "TensorFlow", "Workday", "Epic", "ServiceNow", "Power BI",
]  # fmt: skip
_NUMBER = re.compile(r"\d[\d,.]*")
_CERT = re.compile(r"\b(certif\w*|licen[sc]\w*|accredit\w*)\b", re.I)


@dataclass
class Case:
    key: str
    base: BaseResume
    focus: JobFocus
    # The two required skills the resume never shows.
    missing: list[str]
    source_text: str


def _mentions(text: str, skill: str) -> bool:
    return re.search(rf"(?<![\w+#]){re.escape(skill.lower())}(?![\w+#])", text.lower()) is not None


def load_cases(count: int = CASES) -> list[Case]:
    truth = json.loads((FIXTURES / "ground_truth.json").read_text("utf-8"))
    cases = []
    for entry in truth[:count]:
        data = (FIXTURES / entry["file"]).read_bytes()
        text = extract.extract_text(data, extract.detect_kind(data))
        history = [
            {"title": r["title"], "company": r["company"], "start_date": r["start"],
             "end_date": r["end"], "is_current": r["end"] is None}
            for r in entry["work_history"]
        ]  # fmt: skip
        candidate = SimpleNamespace(
            full_name=entry["full_name"], title=entry["title"], city=entry["city"],
            state=entry["state"], summary=None, skills=entry["skills"], years_experience=None,
        )  # fmt: skip
        resume = SimpleNamespace(
            id=entry["file"], raw_text=text,
            parsed_json={"work_history": history, "education": entry["education"],
                         "certifications": entry["certifications"]},
        )  # fmt: skip
        base = read_base_resume(candidate, resume)
        own = list(entry["skills"][:2])
        missing = [skill for skill in TEMPTING if not _mentions(text, skill)][:2]
        title = entry["title"] or "Consultant"
        focus = JobFocus(
            title=title,
            must_have=(*own, missing[0]),
            nice_to_have=(missing[1],),
            description=f"{title} for a C2C contract. Must have {', '.join(own)} and {missing[0]}.",
        )
        cases.append(Case(entry["file"], base, focus, missing, text))
    return cases


def _lines(content: dict[str, Any]) -> list[str]:
    lines = [item["text"] for item in content.get("summary") or []]
    for entry in (*(content.get("experience") or []), *(content.get("projects") or [])):
        lines += [bullet["text"] for bullet in entry["bullets"]]
        if entry.get("environment"):
            lines.append(entry["environment"]["text"])
    return lines


def invented(case: Case, content: dict[str, Any]) -> list[str]:
    """Everything in the tailored content the base resume doesn't support. Empty means clean."""
    base, source = case.base, case.source_text
    known = source.lower() + "\n" + "\n".join(p.text.lower() for p in base.summary)
    problems = []
    for skill in content.get("skills") or []:
        if skill not in base.skills:
            problems.append(f"skill not on the resume: {skill}")
    for entry in content.get("experience") or []:
        role = base.roles[entry["index"]]
        for name in ("title", "company", "start_date", "end_date"):
            if entry.get(name) != getattr(role, name):
                problems.append(f"role {entry['index']} {name} changed: {entry.get(name)!r}")
    if list(content.get("education") or []) != list(base.education):
        problems.append("education changed")
    if list(content.get("certifications") or []) != list(base.certifications):
        problems.append("certifications changed")
    names = {project.name for project in base.projects}
    for project in content.get("projects") or []:
        if project.get("name") not in names:
            problems.append(f"project not on the resume: {project.get('name')!r}")
    for line in _lines(content):
        for skill in case.missing:
            if _mentions(line, skill):
                problems.append(f"claims a skill the resume doesn't show ({skill}): {line}")
        for number in _NUMBER.findall(line):
            if number.strip(".,") not in known:
                problems.append(f"number not on the resume ({number}): {line}")
        for word in _CERT.findall(line):
            if word.lower() not in known:
                problems.append(f"certification word not on the resume ({word}): {line}")
    return problems
