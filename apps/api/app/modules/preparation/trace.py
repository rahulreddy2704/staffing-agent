"""Does a tailored line trace to the base resume? (rule 14)

A tailored resume may reword, reorder and emphasize only. Every rewritten line (a summary
sentence, a bullet, a recruiter's edit) is checked against its evidence: the base pieces it
came from. check() returns None when it traces, or the first reason it doesn't:

1. numbers: every number must be in the evidence (years, percentages, team sizes, dates);
2. skills: a skill from the vocabulary (the job's skills and the consultant's own) that the
   line mentions must be in the evidence, so a job keyword can't slip into a bullet;
3. names: capitalized words, acronyms and tokens like "C++" or "EC2" must be in the evidence,
   which catches employers, tools, titles, certifications, degrees and months;
4. claims: words that claim seniority or credentials ("led", "managed", "senior",
   "certified") must be in the evidence;
5. overlap: most of the line's content words must come from the evidence, so a rewrite
   rewords its source rather than saying something new.

Lines that fail are never used: a bullet keeps its original wording and a summary sentence is
dropped, and what was refused is shown to the recruiter.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property

from app.ai.grounding import SourceText, ascii_fold, squash
from app.modules.matching.skills import CandidateSkills

MIN_OVERLAP = 0.5
# Below this many content words the overlap rule isn't meaningful.
_MIN_CONTENT_WORDS = 4

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#./&'-]*[A-Za-z0-9+#]|[A-Za-z0-9]")
_SENTENCE_START = re.compile(r"(?:^|[.!?:;]\s+|\n)\s*[(\"'“]?([A-Za-z0-9][A-Za-z0-9+#./&'-]*)")
_WORD = re.compile(r"[a-z]+")

# Claim families: using a word from one needs a word from the same family in the evidence.
_CLAIMS: dict[str, tuple[str, ...]] = {
    "lead": ("led", "lead", "leads", "leading", "leader", "leadership"),
    "manage": ("manage", "managed", "manages", "managing", "manager", "management"),
    "supervise": ("supervise", "supervised", "supervising", "supervisor"),
    "mentor": ("mentor", "mentored", "mentoring", "coached", "coaching", "trained"),
    "direct": ("directed", "directing", "director"),
    "own": ("owned", "owner", "ownership"),
    "architect": ("architect", "architected", "architecting"),
    "spearhead": ("spearhead", "spearheaded", "spearheading", "headed", "pioneered"),
    "oversee": ("oversee", "oversaw", "overseeing", "oversees", "oversight"),
    "senior": ("senior", "sr", "principal", "staff", "chief", "head"),
    "expert": ("expert", "experts", "guru", "specialist"),
    "certify": ("certified", "certification", "certifications", "certificate", "licensed",
                "license", "accredited"),
    "degree": ("degree", "masters", "bachelors", "phd", "doctorate", "mba"),
    "award": ("award", "awarded", "awards", "patent", "patented", "published", "promoted"),
}  # fmt: skip
_CLAIM_OF = {word: family for family, words in _CLAIMS.items() for word in words}
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "by", "for", "from", "has", "have",
        "in", "into", "is", "it", "its", "of", "on", "or", "that", "the", "their", "this", "to",
        "was", "were", "will", "with", "within", "across", "over", "under", "using", "used",
        "use", "via", "per", "through", "while", "also", "more", "most", "than", "then", "both",
        "each", "such", "able", "well", "new", "key", "including", "include", "includes",
        "based", "strong", "solid", "proven", "hands", "deep", "broad", "wide", "highly",
        "years", "year", "experience", "experienced", "skilled", "skills", "skill", "work",
        "worked", "working", "professional", "background",
    }
)  # fmt: skip


@dataclass(frozen=True)
class Evidence:
    """The base resume text a line may draw on."""

    text: str

    @cached_property
    def source(self) -> SourceText:
        return SourceText(self.text)

    @cached_property
    def skills(self) -> CandidateSkills:
        return CandidateSkills([], self.text)

    @cached_property
    def numbers(self) -> set[str]:
        return {_number_key(n) for n in _NUMBER.findall(self.text)}

    @cached_property
    def words(self) -> set[str]:
        return set(_WORD.findall(ascii_fold(self.text).lower()))

    @cached_property
    def stems(self) -> set[str]:
        return {_stem(word) for word in self.words}

    def has_term(self, token: str) -> bool:
        if re.fullmatch(r"[A-Za-z]+", token):
            return self.source.has_word(token)
        return self.source.has(token) or squash(token) in self.source.squashed


def _number_key(value: str) -> str:
    return value.replace(",", "").rstrip(".")


def _stem(word: str) -> str:
    return word[:5]


def _names(text: str) -> list[str]:
    """Capitalized words (not starting a sentence), acronyms and tokens with digits or symbols."""
    starts = {match.start(1) for match in _SENTENCE_START.finditer(text)}
    names = []
    for match in _TOKEN.finditer(text):
        token = match.group(0).strip(".'-/&")
        if not token or token == "I":
            continue
        # "C++", "EC2", "Node.js": a name wherever it appears.
        special = not token.isdigit() and bool(re.search(r"[0-9+#]|[a-z][./][A-Za-z]", token))
        # "Kafka" mid-sentence, or an acronym anywhere; a capital that only starts a sentence
        # isn't a name.
        acronym = token.isupper() and len(token) > 1
        capitalized = any(char.isupper() for char in token)
        if special or acronym or (capitalized and match.start() not in starts):
            names.append(token)
    return names


def check(
    text: str,
    evidence: Evidence,
    *,
    vocabulary: Iterable[str] = (),
    allowed_numbers: Iterable[str] = (),
    min_overlap: float = MIN_OVERLAP,
) -> str | None:
    """None when every fact in `text` is in the evidence, else why not (for the recruiter)."""
    text = " ".join(text.split())
    if not text:
        return "The line is empty."
    allowed = {_number_key(n) for n in allowed_numbers}
    for number in _NUMBER.findall(text):
        if _number_key(number) not in evidence.numbers | allowed:
            return f'Adds the number "{number}", which isn\'t in the resume.'
    line_skills = CandidateSkills([], text)
    for skill in vocabulary:
        if line_skills.evidence(skill) and not evidence.skills.evidence(skill):
            return f'Adds "{skill}", which isn\'t in the resume.'
    for name in _names(text):
        if not evidence.has_term(name):
            return f'Adds "{name}", which isn\'t in the resume.'
    words = _WORD.findall(ascii_fold(text).lower())
    evidence_families = {_CLAIM_OF[w] for w in evidence.words if w in _CLAIM_OF}
    for word in words:
        family = _CLAIM_OF.get(word)
        if family and family not in evidence_families:
            return f'Adds a claim ("{word}") that the resume doesn\'t make.'
    content = [w for w in words if len(w) >= 4 and w not in _STOPWORDS]
    if len(content) >= _MIN_CONTENT_WORDS:
        found = sum(1 for word in content if _stem(word) in evidence.stems)
        if found / len(content) < min_overlap:
            return "Too little of it comes from the resume; keep to rewording the original."
    return None


def years_numbers(years: float | None) -> set[str]:
    """Numbers a summary may use for total experience: whole years, rounded down (7.9 -> 7)."""
    if years is None or years < 1:
        return set()
    return {str(int(years))}
