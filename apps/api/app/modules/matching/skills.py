"""Skill names: one key for the many ways a skill is written, and the evidence that a candidate
has a job's skill. Pure functions, no I/O.

A job asks for "RN license" and a resume says "Registered Nurse"; a job says "3-way matching"
and a resume says "Three-Way Matching". canonical() maps both to the same key: lowercase
ASCII, punctuation and hyphens as spaces, number words as digits, filler words such as
"certification" or "experience" removed, a plural "s" dropped, then the alias table below.

A skill counts as found when it's in the candidate's skill list (or a longer skill contains
it: "Advanced Excel" covers "Excel"), or when the resume text mentions it. The coverage chips
on a match show exactly this, so a recruiter can check every ✓.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from app.ai.grounding import ascii_fold

Kind = Literal["must", "nice"]
Evidence = Literal["skills", "resume"]

# Dropped from either end of a skill: "BLS certification" -> "bls", "experience in SQL" -> "sql".
_FILLER = frozenset(
    {
        "certification", "certifications", "certified", "certificate", "license", "licensed",
        "licensure", "experience", "experienced", "skill", "skills", "knowledge", "proficiency",
        "proficient", "strong", "expert", "expertise", "background", "familiarity", "with", "in",
        "of", "the", "a", "an", "and", "using", "working", "hands", "on", "required", "preferred",
        "active", "current", "valid",
    }
)  # fmt: skip
_NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "ten": "10"}

# canonical key: other ways it's written. Both sides go through the same normalization, so
# entries can be written naturally. Keep this to unambiguous equivalents.
_ALIASES: dict[str, tuple[str, ...]] = {
    "aws": ("amazon web services",),
    "gcp": ("google cloud", "google cloud platform"),
    "azure": ("microsoft azure",),
    "postgresql": ("postgres", "psql"),
    "sql server": ("mssql", "ms sql", "microsoft sql server", "ms sql server"),
    "kubernetes": ("k8s",),
    "golang": ("go", "go lang"),
    "javascript": ("js", "ecmascript"),
    "typescript": ("ts",),
    "node": ("node js", "nodejs"),
    "react": ("react js", "reactjs"),
    "c#": ("c sharp", "csharp"),
    "spring boot": ("springboot", "spring", "spring framework"),
    "rest api": (
        "rest",
        "restful",
        "restful api",
        "restful service",
        "rest service",
        "rest web service",
    ),
    "ci/cd": ("cicd", "ci cd", "continuous integration"),
    "github actions": ("github action", "gh actions"),
    "argo cd": ("argocd",),
    "apache spark": ("spark", "pyspark"),
    "apache airflow": ("airflow",),
    "apache kafka": ("kafka",),
    "dbt": ("data build tool",),
    "power bi": ("powerbi",),
    "excel": ("microsoft excel", "ms excel", "advanced excel"),
    "outlook": ("microsoft outlook", "ms outlook"),
    "powerpoint": ("microsoft powerpoint", "ms powerpoint"),
    "selenium": ("selenium webdriver", "webdriver"),
    "rest assured": ("restassured",),
    "rn": ("registered nurse", "registered nursing", "rn licensure"),
    "lpn": ("licensed practical nurse",),
    "cna": ("certified nursing assistant", "nursing assistant", "nurse aide"),
    "bls": ("basic life support",),
    "acls": ("advanced cardiac life support",),
    "pals": ("pediatric advanced life support",),
    "cpr": ("cardiopulmonary resuscitation",),
    "icu": ("intensive care", "intensive care unit", "critical care", "cvicu", "micu", "sicu"),
    "med surg": ("medical surgical", "med/surg", "medsurg"),
    "cpc": ("certified professional coder",),
    "icd 10": ("icd 10 cm", "icd10", "icd10 cm", "icd 10 pcs"),
    "e/m coding": ("evaluation and management", "e&m coding", "em coding", "e/m"),
    "hcc": ("hcc risk adjustment", "risk adjustment", "hcc coding"),
    "3 way matching": ("3 way match", "3way matching"),
    "netsuite": ("oracle netsuite",),
    "10 key": ("10key", "10 key data entry"),
    "concur": ("sap concur",),
    "forklift": ("fork lift", "forklift operator", "forklift operation"),
    "sit down forklift": ("sit down counterbalance", "counterbalance forklift"),
    "stand up reach truck": ("reach truck", "stand up reach"),
    "order picker": ("order picking", "order selector", "cherry picker"),
    "rf scanner": ("rf scanning", "rf scan", "rf gun", "radio frequency scanner"),
    "pallet jack": ("electric pallet jack", "pallet truck"),
    "manhattan wms": ("manhattan", "manhattan scale"),
    "gd&t": ("geometric dimensioning and tolerancing", "gdt"),
    "blueprint reading": ("blueprint", "reading blueprint", "print reading"),
    "cnc mill setup": ("cnc mill", "cnc milling", "mill setup", "cnc setup"),
    "fanuc": ("fanuc control",),
    "5 axis machining": ("5 axis", "5 axis cnc"),
    "hoyer lift": ("hoyer", "mechanical lift"),
    "pointclickcare": ("point click care", "pcc"),
    "dementia care": ("memory care", "alzheimer care", "alzheimers care"),
    "epic": ("epic emr", "epic ehr", "epic systems"),
}

# Two-letter keys that are safe to look for in resume text. Anything else that short ("go",
# "js") only counts from the skill list.
_SHORT_TEXT_OK = frozenset({"rn", "pe", "qa", "ux", "ui", "ml", "ai", "bi", "hr", "ap", "ar"})


def normalize(value: str) -> str:
    """Lowercase ASCII words, punctuation as spaces, number words as digits."""
    text = ascii_fold(value).lower().replace("'", "").replace("’", "")
    # Keep the characters that carry meaning in skill names (c#, c++, gd&t, ci/cd).
    text = re.sub(r"[^a-z0-9+#&/ ]+", " ", text)
    words = [_NUMBER_WORDS.get(word, word) for word in text.split()]
    return " ".join(words)


def _strip_filler(text: str) -> str:
    words = text.split()
    while words and words[0] in _FILLER:
        words.pop(0)
    while words and words[-1] in _FILLER:
        words.pop()
    if words and len(words[-1]) > 3 and words[-1].endswith("s") and not words[-1].endswith("ss"):
        words[-1] = words[-1][:-1]
    return " ".join(words)


def _base(value: str) -> str:
    return _strip_filler(normalize(value))


@lru_cache(maxsize=1)
def _variant_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for key, variants in _ALIASES.items():
        canonical_key = _base(key)
        for variant in (key, *variants):
            index.setdefault(_base(variant), canonical_key)
    return index


@lru_cache(maxsize=4096)
def canonical(value: str) -> str:
    """The comparison key for a skill: canonical("Three-Way Matching") == canonical("3-way
    matching")."""
    base = _base(value)
    return _variant_index().get(base, base)


@lru_cache(maxsize=4096)
def spellings(key: str) -> tuple[str, ...]:
    """Every normalized way to write a canonical key, longest first (for text search)."""
    forms = {key} | {variant for variant, target in _variant_index().items() if target == key}
    return tuple(sorted(forms, key=len, reverse=True))


def normalize_text(text: str) -> str:
    """Resume text in the same form as skill keys, for phrase search."""
    return " " + normalize(text) + " "


def _in_text(key: str, text: str) -> bool:
    for form in spellings(key):
        if len(form) < 3 and form not in _SHORT_TEXT_OK:
            continue
        # Whole words only, with an optional plural "s" ("rest api" finds "REST APIs").
        if re.search(rf"(?<![a-z0-9]){re.escape(form)}s?(?![a-z0-9])", text):
            return True
    return False


def mentioned(text: str) -> set[str]:
    """Canonical keys of the known skills (the alias table) that `text` names."""
    normalized = normalize_text(text)
    return {key for key in set(_variant_index().values()) if _in_text(key, normalized)}


@dataclass(frozen=True, slots=True)
class SkillEvidence:
    skill: str
    kind: Kind
    found: bool
    evidence: Evidence | None

    def as_json(self) -> dict[str, object]:
        return {
            "skill": self.skill,
            "kind": self.kind,
            "found": self.found,
            "evidence": self.evidence,
        }


class CandidateSkills:
    """A candidate's skills and resume text, prepared once for many lookups."""

    def __init__(self, skills: list[str], resume_text: str | None) -> None:
        self.keys = {canonical(skill) for skill in skills if skill.strip()}
        self._key_words = [set(key.split()) for key in self.keys]
        self._text = normalize_text(resume_text) if resume_text else ""

    def evidence(self, skill: str) -> Evidence | None:
        key = canonical(skill)
        if not key:
            return None
        if key in self.keys:
            return "skills"
        words = set(key.split())
        if (len(key) >= 3 or key in _SHORT_TEXT_OK) and any(
            words <= key_words for key_words in self._key_words
        ):
            return "skills"
        if self._text and _in_text(key, self._text):
            return "resume"
        return None

    def coverage(self, must: list[str], nice: list[str]) -> list[SkillEvidence]:
        groups: tuple[tuple[Kind, list[str]], ...] = (("must", must), ("nice", nice))
        result = []
        for kind, skills in groups:
            for skill in skills:
                found = self.evidence(skill)
                result.append(SkillEvidence(skill, kind, found is not None, found))
        return result


def keyword_terms(skills: list[str]) -> list[str]:
    """Search phrases for a job's skills: each skill's spellings, deduplicated."""
    terms: list[str] = []
    for skill in skills:
        for form in spellings(canonical(skill)):
            if (len(form) >= 3 or form in _SHORT_TEXT_OK) and form not in terms:
                terms.append(form)
    return terms
