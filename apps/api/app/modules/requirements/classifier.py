"""The C2C classifier: what a requirement says about tax terms, visas and third parties.

Rules, not the LLM. Vendors state these in a small set of stock phrases ("C2C", "W2 only",
"USC/GC only", "No H1B", "no third party"), and a bench recruiter has to see why a role was
hidden. So every verdict cites the clause it came from, and nothing is decided from text
that isn't there (rule 6). It runs in microseconds with no API key.

How it reads a posting:
1. Emails and URLs are blanked, and the text is split into clauses (lines, sentences,
   bullets, brackets, " - " in subject lines).
2. Terms are found: tax terms (C2C, W2, 1099), visas (USC, GC, H1B, OPT...) and third
   parties. Short, ambiguous tokens (GC, TN, OPT, CPT, L2, EAD, H4) count only in a visa
   context: "Nashville, TN" is a state and "GC tuning" is garbage collection.
3. Adjacent terms form a run ("USC/GC", "C2C or W2"), and each run gets a polarity from the
   words around it: refused ("No H1B", "C2C not allowed"), exclusive ("W2 only",
   "Visa: USC, GC", "must be a US citizen"), explicitly fine ("H1B OK") or plain.
4. The runs are combined into the verdict (classify()).
"""

import re
from dataclasses import dataclass, field
from typing import Any

VERSION = "c2c-rules-1"
SNIPPET_LENGTH = 160

# Every EAD a posting can mean by a bare "EAD".
ALL_EADS = ("gc_ead", "h4_ead", "l2_ead", "opt_ead", "stem_opt_ead")


@dataclass(frozen=True, slots=True)
class _Pattern:
    kind: str  # "tax", "visa" or "third_party"
    values: tuple[str, ...]
    regex: re.Pattern[str]
    case_sensitive: bool = False
    # Counts only next to another visa term, in a visa context or with a cue ("No OPT").
    ambiguous: bool = False


def _p(kind: str, values: str | tuple[str, ...], pattern: str, **options: bool) -> _Pattern:
    flags = 0 if options.get("case_sensitive") else re.IGNORECASE
    names = (values,) if isinstance(values, str) else values
    return _Pattern(kind, names, re.compile(pattern, flags), **options)


# Longest match wins where patterns overlap ("GC EAD" over "GC" and "EAD").
_PATTERNS = (
    _p("tax", "c2c", r"\bc2c\b|\bcorp(?:oration)?[\s-]*(?:to|2)[\s-]*corp(?:oration)?\b"),
    _p("tax", "w2", r"\bw[\s-]?2\b"),
    _p("tax", "1099", r"\b1099\b"),
    _p("visa", "gc_ead", r"\b(?:gc|green[\s-]?card)[\s-]*ead\b"),
    _p("visa", "h4_ead", r"\bh[\s-]?4[\s-]*ead\b"),
    _p("visa", "l2_ead", r"\bl[\s-]?2[\s-]*ead\b"),
    _p("visa", "stem_opt_ead", r"\bstem[\s-]*opt(?:[\s-]*ead)?\b"),
    _p("visa", "opt_ead", r"\bopt[\s-]*ead\b"),
    _p("visa", "h1b", r"\bh[\s-]?1[\s-]?b\b"),
    _p("visa", "us_citizen", r"\busc'?s?\b|\b(?:us|u\s?s|united\s+states)\s+citizens?(?:hip)?\b"),
    _p("visa", "green_card", r"\bgreen[\s-]?cards?\b|\bpermanent\s+residen(?:ts?|cy)\b"),
    _p("visa", "green_card", r"\bGCs?\b|\bLPR\b", case_sensitive=True, ambiguous=True),
    _p("visa", "opt_ead", r"\bOPT\b(?![\s-]*(?:out|in)\b)", case_sensitive=True, ambiguous=True),
    _p("visa", "cpt", r"\bCPT\b", case_sensitive=True, ambiguous=True),
    _p("visa", "tn", r"\bTN\b", case_sensitive=True, ambiguous=True),
    _p("visa", "h4_ead", r"\bH-?4\b", case_sensitive=True, ambiguous=True),
    _p("visa", "l2_ead", r"\bL-?2\b", case_sensitive=True, ambiguous=True),
    _p("visa", "h1b", r"\bH-?1\b", case_sensitive=True, ambiguous=True),
    _p("visa", ALL_EADS, r"\bEADs?\b", case_sensitive=True, ambiguous=True),
    _p("visa", "us_citizen", r"\bcitizens?(?:hip)?\b", ambiguous=True),
    _p(
        "third_party",
        "third_party",
        r"\b(?:3rd|third)[\s-]*part(?:y|ies)(?:\s+(?:vendors?|candidates?|consultants?|"
        r"resumes?|profiles?|agenc(?:y|ies)|employers?|submissions?))?\b"
        r"|\bsub[\s-]?(?:vendors?|contractors?)\b|\blayer(?:s|ing|ed)?\b",
    ),
)

# Words that make an ambiguous visa token a visa.
_VISA_CONTEXT = re.compile(
    r"\b(?:visas?|holders?|status|sponsor\w*|work\s+auth\w*|authoriz\w*|transfers?|"
    r"citizens?\w*|usc|green\s+cards?|h-?1b|ead)\b",
    re.IGNORECASE,
)

_NOUNS = (
    r"(?:candidates?|consultants?|holders?|profiles?|resumes?|applicants?|employees?|"
    r"employment|basis|roles?|positions?|contracts?|visas?|status|transfers?|citizens?|"
    r"submissions?)"
)
_FILLER = rf"(?:{_NOUNS}|is|are|also|both|all|will|would|be|it|this|please)"
# What may sit between two terms of one run: "USC/GC", "C2C or W2", "H1B, H4 EAD and L2".
_JOINER = re.compile(
    rf"^(?:[\s/,&+|]|\b(?:and|or|nor|on|via|through|with)\b|\b{_NOUNS}\b)*$", re.IGNORECASE
)

_NEGATION_BEFORE = re.compile(
    r"(?:\b(?:no|not|non|without|never|except|excluding|nor|cannot|can'?t|can\s+not|"
    r"don'?t|doesn'?t|do\s+not|does\s+not|won'?t|will\s+not|isn'?t|aren'?t|unable\s+to)\b"
    r"(?:\s+\w+){0,2}|\bother\s+than|\bbut\s+not)[\s:\-]*$",
    re.IGNORECASE,
)
_ONLY_BEFORE = re.compile(
    r"(?:\bonly(?:\s+(?:on|through|via|as|for|with|accept(?:ing)?|consider(?:ing)?))?"
    r"|\b(?:must|should|has\s+to|have\s+to|needs?\s+to)\s+be(?:\s+(?:a|an))?"
    r"|\b(?:limited|restricted)\s+to|\brequires?|\brequired\s*:)[\s:\-]*$",
    re.IGNORECASE,
)
_NEGATION_AFTER = re.compile(
    rf"^[\s:\-=]*(?:\b{_FILLER}\s+){{0,3}}"
    # A trailing "no" refuses ("C2C: No"); in "USC/GC no H1B" it starts a clause of its own.
    r"(?:not\b|n't\b|no\b(?=\s*(?:$|[,.;:)]))|never\b|cannot\b|can'?t\b|"
    r"do\s+not\b|don'?t\b|won'?t\b|need\s+not\b|excluded\b|prohibited\b)",
    re.IGNORECASE,
)
_ONLY_AFTER = re.compile(
    rf"^[\s:\-]*(?:\b{_FILLER}\s+){{0,2}}(?:only\b|required\b|mandatory\b|a\s+must\b)",
    re.IGNORECASE,
)
_FINE_AFTER = re.compile(
    rf"^[\s:\-]*(?:\b{_FILLER}\s+){{0,2}}"
    r"(?:ok\b|okay\b|fine\b|allowed\b|accepted\b|acceptable\b|welcome\b|good\b|works\b|"
    r"can\s+apply\b|eligible\b|possible\b)",
    re.IGNORECASE,
)
# A labelled line: "Visa: USC, GC", "Tax terms: C2C/W2", "Employment Type: Contract - W2".
_LABEL = re.compile(
    r"^\s*(?:visas?(?:\s+(?:status|types?|requirements?|accepted))?|work\s+auth(?:orization)?"
    r"|(?:accepted|eligible)\s+visas?|citizenship|tax\s+terms?|terms|employment(?:\s+type)?"
    r"|engagement(?:\s+type)?|contract\s+type|job\s+type|position\s+type|type)\s*[:=\-]",
    re.IGNORECASE,
)
_NO_SPONSORSHIP = re.compile(
    r"\bvisa[\s-]*independent\b|\bsponsor(?:ship|ing)?\b[^.\n]{0,60}"
    r"\b(?:not|n't|unavailable|unable)\b|\b(?:no|not|without|cannot|can'?t|unable\s+to|"
    r"won'?t|will\s+not|does\s+not|do\s+not)\b(?:\s+\w+){0,3}\s+sponsor(?:ship|ing)?\b",
    re.IGNORECASE,
)
_DIRECT_ONLY = re.compile(
    r"\bdirect\s+(?:candidates?|applicants?|consultants?|w-?2\s+candidates?)\s+only\b"
    r"|\bonly\s+direct\s+(?:candidates?|applicants?|consultants?)\b|\bno\s+vendors?\b",
    re.IGNORECASE,
)
_FULL_TIME = re.compile(
    r"\bfull[\s-]?time\s+(?:employment|position|role|job|opportunity|only)\b|\bfte\b"
    r"|\bdirect[\s-]?hire\b|\bpermanent\s+(?:position|role|job|placement|opportunity)\b"
    r"|\b(?:job|employment|position)\s+type\s*:\s*full[\s-]?time\b",
    re.IGNORECASE,
)
_CONTRACT = re.compile(
    r"\bcontract(?:or|ual)?\b|\bc2h\b|\b\d+\s*\+?\s*(?:months?|mos?)\b|\bduration\b",
    re.IGNORECASE,
)
# Dice's "Contract - Independent", and "independent contractor": 1099 terms.
_INDEPENDENT = re.compile(
    r"\bcontract\s*-\s*independent\b|\bindependent\s+contract(?:or|ors|ing)?\b", re.IGNORECASE
)
_SUBJECT_LINE = re.compile(r"^\s*(?:subject|subj|re|fwd?)\s*:", re.IGNORECASE)
_IGNORE = re.compile(r"\b(?:ignore|disregard)\b", re.IGNORECASE)

_EMAIL_OR_URL = re.compile(r"\S+@\S+\.\w+|https?://\S+|\bwww\.\S+", re.IGNORECASE)
_US_DOTTED = re.compile(r"\bU\.S\.(?=[\s,])|\bu\.s\.(?=[\s,])")
_DASHES = str.maketrans({"–": "-", "—": "-", "‐": "-", "‑": "-", "’": "'", "‘": "'"})
# Clause boundaries. A period ends a clause only before a space or the end ("$65.50" stays).
_BOUNDARY = re.compile(r"\n|[;|•*!?()\[\]]|\.(?=\s|$)|\s-{1,2}\s")


@dataclass(frozen=True, slots=True)
class Evidence:
    field: str
    text: str


@dataclass(frozen=True, slots=True)
class Classification:
    c2c_allowed: bool | None
    c2c_confidence: float | None
    tax_terms: list[str]
    work_auth_allowed: list[str]
    work_auth_blocked: list[str]
    third_party_ok: bool | None
    evidence: list[Evidence] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        """What's stored in job_orders.classification."""
        return {
            "version": VERSION,
            "evidence": [{"field": e.field, "text": e.text} for e in self.evidence],
        }


@dataclass(slots=True)
class _Term:
    start: int
    end: int
    kind: str
    values: tuple[str, ...]
    ambiguous: bool


@dataclass(slots=True)
class _Run:
    terms: list[_Term]
    polarity: str  # "refused", "exclusive", "label", "list", "fine", "plain"
    span: tuple[int, int]  # the clause, as offsets into the posting
    in_subject: bool = False  # on an email's "Subject:" line


def _prepare(text: str) -> str:
    """Same length as the input, so offsets map back: dashes and quotes made ASCII, emails and
    URLs blanked (their "c2c" or "w2" is not a term), "U.S." made "US  "."""
    prepared = text.translate(_DASHES)
    prepared = _EMAIL_OR_URL.sub(lambda m: " " * len(m.group(0)), prepared)
    return _US_DOTTED.sub("US  ", prepared)


def _clauses(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for match in _BOUNDARY.finditer(text):
        if match.start() > start:
            spans.append((start, match.start()))
        start = match.end()
    if start < len(text):
        spans.append((start, len(text)))
    return [(s, e) for s, e in spans if text[s:e].strip()]


def _find_terms(clause: str) -> list[_Term]:
    found = []
    for pattern in _PATTERNS:
        for match in pattern.regex.finditer(clause):
            found.append(
                _Term(match.start(), match.end(), pattern.kind, pattern.values, pattern.ambiguous)
            )
    found.sort(key=lambda t: (t.start, -(t.end - t.start)))
    terms: list[_Term] = []
    for term in found:
        if terms and term.start < terms[-1].end:
            continue  # overlaps a longer or earlier match
        terms.append(term)
    return terms


def _group(clause: str, terms: list[_Term]) -> list[list[_Term]]:
    runs: list[list[_Term]] = []
    for term in terms:
        if runs and _JOINER.match(clause[runs[-1][-1].end : term.start]):
            runs[-1].append(term)
        else:
            runs.append([term])
    return runs


def _keep_ambiguous(clause: str, run: list[_Term], before: str, after: str) -> list[_Term]:
    """Drop ambiguous visa tokens that aren't used as visas here."""
    visas = [t for t in run if t.kind == "visa"]
    context = len(visas) >= 2 or _VISA_CONTEXT.search(clause) is not None
    cue = bool(
        _NEGATION_BEFORE.search(before)
        or _ONLY_BEFORE.search(before)
        or _ONLY_AFTER.match(after)
        or _NEGATION_AFTER.match(after)
    )
    kept = []
    for term in run:
        if term.ambiguous:
            is_tn = term.values == ("tn",)
            if not (context or (cue and not is_tn)):
                continue
            if is_tn and len(visas) < 2 and not re.match(r"\s*(?:visa|holders?|status)", after):
                continue
        kept.append(term)
    return kept


def _polarity(clause: str, run: list[_Term], before: str, after: str) -> str:
    if _NEGATION_AFTER.match(after) or _NEGATION_BEFORE.search(before):
        return "refused"
    if _ONLY_AFTER.match(after) or _ONLY_BEFORE.search(before):
        return "exclusive"
    if _FINE_AFTER.match(after):
        return "fine"
    if _LABEL.match(clause[: run[0].start]):
        return "label"
    rest = (clause[: run[0].start] + " " + after).strip(" \t:-,/")
    visas = [t for t in run if t.kind == "visa"]
    if len(visas) >= 2 and not rest:
        return "list"  # a bare "USC/GC/GC-EAD" line is the accepted list
    return "plain"


def _runs(text: str) -> list[_Run]:
    runs: list[_Run] = []
    for span in _clauses(text):
        clause = text[span[0] : span[1]]
        if _IGNORE.search(clause):
            continue  # 'please ignore the "W2 Only" in the subject': a retraction, not a term
        line = text[text.rfind("\n", 0, span[0]) + 1 : span[1]]
        subject = _SUBJECT_LINE.match(line) is not None
        for group in _group(clause, _find_terms(clause)):
            before = clause[: group[0].start]
            after = clause[group[-1].end :]
            group = _keep_ambiguous(clause, group, before, after)
            if not group:
                continue
            before, after = clause[: group[0].start], clause[group[-1].end :]
            polarity = _polarity(clause, group, before, after)
            if polarity == "refused" and len(group) > 1 and _NEGATION_BEFORE.search(before):
                # "No C2C, W2 only": the refusal covers the list up to its last comma, and the
                # words after it describe the last part.
                tail_cue = (
                    "exclusive"
                    if _ONLY_AFTER.match(after)
                    else "fine"
                    if _FINE_AFTER.match(after)
                    else None
                )
                comma = next(
                    (
                        i
                        for i in range(len(group) - 1, 0, -1)
                        if "," in clause[group[i - 1].end : group[i].start]
                    ),
                    None,
                )
                if tail_cue and comma is not None:
                    runs.append(_Run(group[:comma], "refused", span, subject))
                    runs.append(_Run(group[comma:], tail_cue, span, subject))
                    continue
            runs.append(_Run(group, polarity, span, subject))
    return runs


def _snippet(clause: str) -> str:
    return re.sub(r"\s+", " ", clause).strip()[:SNIPPET_LENGTH]


def _values(run: _Run, kind: str) -> set[str]:
    return {value for term in run.terms if term.kind == kind for value in term.values}


def classify(text: str) -> Classification:
    prepared = _prepare(text)
    runs = _runs(prepared)
    evidence: list[Evidence] = []

    def cite(name: str, run: _Run) -> None:
        evidence.append(Evidence(name, _snippet(text[run.span[0] : run.span[1]])))

    # --- Tax terms --------------------------------------------------------------------------
    refused: set[str] = set()
    strong: set[str] = set()  # "W2 only", "must be on C2C"
    labelled: set[str] = set()  # "Tax terms: C2C/W2"
    mentioned: set[str] = set()
    for run in runs:
        values = _values(run, "tax")
        if not values:
            continue
        cite("tax_terms", run)
        if run.polarity == "refused":
            refused |= values
        elif run.in_subject:
            # The body is the more specific statement: an email's "W2 Only" subject is
            # overruled by a body that says "W2 and C2C are fine".
            mentioned |= values
        elif run.polarity == "exclusive":
            strong |= values
        elif run.polarity == "label":
            labelled |= values
        else:
            mentioned |= values
    for match in _INDEPENDENT.finditer(prepared):
        mentioned.add("1099")
        evidence.append(Evidence("tax_terms", _line_around(text, match.start())))
    if strong:
        accepted = strong - refused
    elif labelled:
        accepted = (labelled | mentioned) - refused
    else:
        accepted = mentioned - refused

    c2c: bool | None
    confidence: float | None
    if "c2c" in refused:
        c2c, confidence = False, 0.95
    elif "c2c" in accepted:
        c2c, confidence = True, 0.95
    elif "c2c" in mentioned or "c2c" in labelled:
        c2c, confidence = False, 0.7  # offered somewhere, but an "only" elsewhere excludes it
    elif accepted:
        c2c, confidence = False, 0.9 if (strong or labelled or refused) else 0.8
    elif (full_time := _FULL_TIME.search(prepared)) and not _CONTRACT.search(prepared):
        c2c, confidence = False, 0.7
        evidence.append(Evidence("tax_terms", _line_around(text, full_time.start())))
    else:
        c2c, confidence = None, None

    # --- Visas ------------------------------------------------------------------------------
    blocked: set[str] = set()
    restricted: set[str] = set()
    fine: set[str] = set()
    for run in runs:
        values = _values(run, "visa")
        if not values:
            continue
        if run.polarity == "refused":
            blocked |= values
            cite("work_auth_blocked", run)
        elif run.polarity in ("exclusive", "label", "list"):
            restricted |= values
            cite("work_auth_allowed", run)
        elif run.polarity == "fine":
            fine |= values
    for match in _NO_SPONSORSHIP.finditer(prepared):
        blocked.add("h1b")
        evidence.append(Evidence("work_auth_blocked", _line_around(text, match.start())))
    allowed = (restricted | fine) - blocked if restricted else set()

    # --- Third parties ----------------------------------------------------------------------
    third_party: bool | None = None
    for run in runs:
        if not _values(run, "third_party"):
            continue
        if run.polarity == "refused":
            third_party = False
            cite("third_party_ok", run)
        elif run.polarity == "fine" and third_party is None:
            third_party = True
            cite("third_party_ok", run)
    direct = _DIRECT_ONLY.search(prepared)
    if direct:
        third_party = False
        evidence.append(Evidence("third_party_ok", _line_around(text, direct.start())))

    return Classification(
        c2c_allowed=c2c,
        c2c_confidence=confidence,
        tax_terms=sorted(accepted),
        work_auth_allowed=sorted(allowed),
        work_auth_blocked=sorted(blocked),
        third_party_ok=third_party,
        evidence=list(dict.fromkeys(evidence)),
    )


def _line_around(text: str, index: int) -> str:
    start = text.rfind("\n", 0, index) + 1
    end = text.find("\n", index)
    return _snippet(text[start : end if end != -1 else len(text)])
