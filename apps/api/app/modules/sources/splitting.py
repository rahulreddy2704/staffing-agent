"""Split a vendor email that lists several requirements into one text per requirement.

Rules, tried in order; the first that finds two or more requirements wins:
1. tables: an HTML table with a title column (one requirement per row), or several key/value
   tables that each have a title row (one requirement per table);
2. fields: the same title label ("Job Title:", "Position:", "Role:") repeated;
3. numbered: numbered headers ("1) Java Developer", "Req #2: ...", "Requirement 3");
4. separators: lines of dashes or equals signs between requirement-like blocks.
Otherwise the email is one requirement.

Quoted reply chains are dropped (a forward keeps the forwarded message). The vendor's intro
before the first requirement and the signature after the last are returned separately so the
caller can copy them onto every part. Nothing is rewritten: every part is lines of the email.
"""

import re
from dataclasses import dataclass

from app.modules.sources.html_doc import HtmlDoc, html_text, stream_text

MAX_PARTS = 30
SHARED_MAX_CHARS = 1500

_TITLE_KEYS = frozenset(
    {
        "job title", "title", "position", "position title", "position name", "role", "job role",
        "role name", "job position", "requirement", "requirement title", "job name",
        "designation", "job", "opening",
    }
)  # fmt: skip
_LOCATION_KEYS = frozenset({"location", "job location", "work location", "locations"})
_FIELD_KEYS = _TITLE_KEYS | _LOCATION_KEYS | frozenset(
    {
        "duration", "contract duration", "contract length", "rate", "pay rate", "bill rate",
        "client", "end client", "job id", "req id", "requirement id", "job code", "visa",
        "work authorization", "experience", "years of experience", "skills", "primary skills",
        "must have", "must have skills", "mandatory skills", "required skills", "job description",
        "description", "jd", "interview", "interview mode", "interview process", "start date",
        "mode", "work mode", "job type", "employment type", "tax terms", "positions", "openings",
        "no of positions", "number of positions", "remote", "onsite", "hybrid", "contract",
    }
)  # fmt: skip

_FIELD = re.compile(
    r"^\s*[*•\-]?\s*\**(?P<key>[A-Za-z][A-Za-z /&().#'-]{0,40}?)\**\s*[:：]\**\s*(?P<value>.*?)\s*$"
)
_SEPARATOR = re.compile(r"^\s*(?:[-=_*~#•]\s*){5,}$")
_PREFIX = r"(?:req(?:uirement)?|position|job|role|opening|opportunity)s?\s*(?:#|no\.?|number)?\s*"
_LABEL = re.compile(
    rf"^\s*[*#]*\s*(?P<word>{_PREFIX})(?P<n>\d{{1,2}})\s*[:.)\-]?\s*[*#]*\s*$", re.I
)
_NUMBERED = re.compile(
    rf"^\s*[*#]*\s*(?P<word>{_PREFIX})?(?P<n>\d{{1,2}})\s*(?P<punct>[.):\-])\s*(?P<title>\S.{{2,120}}?)\s*[*#]*\s*$",
    re.I,
)
_ROLE_WORD = re.compile(
    r"\b(developer|engineer|analyst|architect|manager|administrator|admin|consultant|lead|"
    r"specialist|tester|qa|scientist|designer|programmer|dba|devops|sre|support|coordinator|"
    r"director|owner|master|officer|associate|technician|modeler|steward|writer|trainer)s?\b",
    re.I,
)
_REQUIREMENT_WORD = re.compile(
    r"\b(location|duration|rate|experience|skills?|client|visa|remote|onsite|hybrid|contract|"
    r"c2c|w2|months?)\b",
    re.I,
)
_SIGNOFF = re.compile(
    r"^\s*(thanks|thank you|thanks (and|&) regards|thanks ?& ?rgds|regards|best regards|"
    r"warm regards|kind regards|with regards|best|sincerely|cheers)\s*[,.!]*\s*$",
    re.I,
)
_SIG_DELIMITER = re.compile(r"^--\s*$")
_DISCLAIMER = re.compile(
    r"^\s*(disclaimer|confidentiality notice|if you are not the intended recipient|"
    r"this (e-?mail|message|communication) (and any|is intended|contains|may contain)|"
    r"to unsubscribe|unsubscribe)",
    re.I,
)
_REPLY_MARKER = re.compile(
    r"^\s*(-{2,}\s*(original message|forwarded message)\s*-{2,}|on .{5,200}\bwrote:\s*$|"
    r"begin forwarded message:)",
    re.I,
)
_HEADER_LINE = re.compile(r"^\s*\*?(from|sent|date|to|cc|bcc|subject)\s*:\*?\s", re.I)


@dataclass(frozen=True, slots=True)
class Requirement:
    title: str | None
    location: str | None
    text: str


@dataclass(frozen=True, slots=True)
class SplitResult:
    requirements: list[Requirement]
    # The rule that split the email; None when it is one requirement.
    rule: str | None
    preamble: str
    footer: str


def _key(raw: str) -> str:
    key = re.sub(r"\s+", " ", raw.strip().lower().replace("*", ""))
    return key.split("/")[0].strip()


def _field(line: str) -> tuple[str, str] | None:
    match = _FIELD.match(line)
    if not match or _key(match["key"]) not in _FIELD_KEYS:
        return None
    return _key(match["key"]), match["value"].strip(" *|")


def _title_value(line: str) -> str | None:
    found = _field(line)
    if found and found[0] in _TITLE_KEYS and 2 <= len(found[1]) <= 120:
        return found[1]
    return None


def _first_value(lines: list[str], keys: frozenset[str]) -> str | None:
    for line in lines:
        found = _field(line)
        if found and found[0] in keys and 2 <= len(found[1]) <= 200:
            return found[1]
    return None


def _join(lines: list[str]) -> str:
    return "\n".join(lines).strip()


def _cap(text: str) -> str:
    text = text.strip()
    return text if len(text) <= SHARED_MAX_CHARS else text[:SHARED_MAX_CHARS].rstrip() + " …"


def _is_header_block(lines: list[str], index: int) -> bool:
    """An Outlook-style forward header: From: ... then Sent:/Date: and To:/Subject: lines."""
    if not re.match(r"^\s*\*?from\s*:", lines[index], re.I):
        return False
    following = lines[index + 1 : index + 6]
    return sum(1 for line in following if _HEADER_LINE.match(line)) >= 2


def _drop_quoted_chain(lines: list[str]) -> list[str]:
    for i, line in enumerate(lines):
        marker = bool(_REPLY_MARKER.match(line))
        if not marker and not _is_header_block(lines, i):
            continue
        head = lines[:i]
        if len(re.sub(r"\s+", "", "".join(head))) >= 200:
            return head  # a reply with its own content: the quoted thread isn't the requirement
        # A forward (or a short note on top): keep the forwarded message, minus its headers.
        j = i + 1 if marker else i
        while j < len(lines) and (_HEADER_LINE.match(lines[j]) or not lines[j].strip()):
            j += 1
        return head + _drop_quoted_chain(lines[j:])
    return lines


def clean_lines(text: str) -> list[str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\xa0", " ").replace("​", "").replace("\t", " ")
    lines = [line.rstrip() for line in text.split("\n")]
    lines = [line for line in lines if not line.lstrip().startswith(">")]
    lines = _drop_quoted_chain(lines)
    cleaned: list[str] = []
    for line in lines:
        if not line.strip() and (not cleaned or not cleaned[-1].strip()):
            continue  # collapse runs of blank lines
        cleaned.append(line)
    while cleaned and not cleaned[-1].strip():
        cleaned.pop()
    return cleaned


def _requirement_title(lines: list[str], index: int) -> bool:
    """A title label followed by other requirement labels (a signature's "Title: Senior
    Recruiter" is followed by a phone number, not a location or duration)."""
    if not _title_value(lines[index]):
        return False
    following = [line for line in lines[index + 1 : index + 8] if line.strip()][:4]
    return any((found := _field(line)) and found[0] not in _TITLE_KEYS for line in following)


def _footer_start(lines: list[str]) -> int:
    """Where the signature (or disclaimer) starts: the first sign-off in the lower part of the
    email with no requirement after it. len(lines) when there is none."""
    last_title = max((i for i in range(len(lines)) if _requirement_title(lines, i)), default=-1)
    for i in range(max(int(len(lines) * 0.4), last_title + 1), len(lines)):
        line = lines[i]
        if _SIGNOFF.match(line) or _SIG_DELIMITER.match(line) or _DISCLAIMER.match(line):
            return i
    return len(lines)


def _extend_up(lines: list[str], start: int, floor: int) -> int:
    """Move a block start up over blank, separator and "Requirement 2" label lines."""
    while start - 1 > floor:
        above = lines[start - 1]
        if above.strip() and not _SEPARATOR.match(above) and not _LABEL.match(above):
            break
        start -= 1
    while start < len(lines) and not lines[start].strip():
        start += 1
    return start


def _blocks(lines: list[str], starts: list[int]) -> list[list[str]]:
    ends = [*starts[1:], len(lines)]
    return [lines[s:e] for s, e in zip(starts, ends, strict=True)]


def _by_fields(lines: list[str]) -> tuple[list[int], list[str]] | None:
    titled = [(i, _field(line)) for i, line in enumerate(lines) if _title_value(line)]
    counts: dict[str, int] = {}
    for _, found in titled:
        assert found
        counts[found[0]] = counts.get(found[0], 0) + 1
    repeated = [key for key, count in counts.items() if count >= 2]
    if not repeated:
        return None
    title_key = max(repeated, key=lambda key: counts[key])
    titles = [i for i, found in titled if found and found[0] == title_key]

    # A block may start with other labels above its title ("Job ID:", "Client:").
    start, j = titles[0], titles[0] - 1
    while j >= 0 and titles[0] - j <= 8:
        line = lines[j]
        if not line.strip() or _SEPARATOR.match(line) or _LABEL.match(line):
            j -= 1
            continue
        if _field(line) is None:
            break
        start, j = j, j - 1
    first = _field(lines[start])
    start_key = first[0] if first else title_key
    key_lines = [i for i, line in enumerate(lines) if (f := _field(line)) and f[0] == start_key]
    interleaved = len(key_lines) == len(titles) and all(
        k <= t and (n == 0 or k > titles[n - 1])
        for n, (k, t) in enumerate(zip(key_lines, titles, strict=True))
    )
    anchors = key_lines if interleaved else titles

    starts, floor = [], -1
    for anchor in anchors:
        starts.append(_extend_up(lines, anchor, floor))
        floor = anchor
    blocks = _blocks(lines, starts)
    if any(len(_join(block)) < 40 for block in blocks):
        return None
    names = [_title_value(lines[t]) or "" for t in titles]
    return starts, names


def _by_numbers(lines: list[str]) -> tuple[list[int], list[str]] | None:
    heads: dict[tuple[str, str], list[tuple[int, int, str]]] = {}
    for i, line in enumerate(lines):
        label = _LABEL.match(line)
        if label:
            following = [line for line in lines[i + 1 : i + 3] if line.strip()]
            if following and len(following[0].strip()) <= 120:
                style = (label["word"].strip().lower()[:3], "label")
                heads.setdefault(style, []).append((i, int(label["n"]), following[0].strip()))
            continue
        numbered = _NUMBERED.match(line)
        if numbered and _field(line) is None:
            style = ((numbered["word"] or "").strip().lower()[:3], numbered["punct"])
            heads.setdefault(style, []).append((i, int(numbered["n"]), numbered["title"].strip()))

    for group in heads.values():
        picked, expected = [], 1
        for head in group:
            if head[1] == expected:
                picked.append(head)
                expected += 1
        if len(picked) < 2:
            continue
        starts = [i for i, _, _ in picked]
        blocks = _blocks(lines, starts)
        valid = all(
            len([line for line in block if line.strip()]) >= 3
            and len(_join(block)) >= 80
            and (_ROLE_WORD.search(title) or any(_field(line) for line in block))
            for block, (_, _, title) in zip(blocks, picked, strict=True)
        )
        if valid:
            return starts, [title for _, _, title in picked]
    return None


def _looks_like_requirement(lines: list[str]) -> bool:
    text = _join(lines)
    if len(text) < 80:
        return False
    first = next((line.strip() for line in lines if line.strip()), "")
    titled = any(_title_value(line) for line in lines) or (
        len(first) <= 120 and bool(_ROLE_WORD.search(first))
    )
    return titled and (any(_field(line) for line in lines) or bool(_REQUIREMENT_WORD.search(text)))


def _by_separators(lines: list[str]) -> tuple[list[int], list[str]] | None:
    segments, start = [], 0
    for i, line in enumerate([*lines, "-----"]):
        if _SEPARATOR.match(line):
            if any(part.strip() for part in lines[start:i]):
                segments.append((start, i))
            start = i + 1
    wanted = [(s, e) for s, e in segments if _looks_like_requirement(lines[s:e])]
    if len(wanted) < 2:
        return None
    starts = [_extend_up(lines, s, -1) for s, _ in wanted]
    titles = []
    for s, e in wanted:
        block = lines[s:e]
        first = next((line.strip() for line in block if line.strip()), "")
        titles.append(_first_value(block, _TITLE_KEYS) or first[:120])
    # Anything after the last requirement's own segment is shared footer text.
    return starts + [wanted[-1][1]], titles


def _by_tables(html: str) -> SplitResult | None:
    doc = HtmlDoc()
    doc.feed(html)
    doc.close()
    stream = doc.text
    rows_of = [[row for row in t["rows"] if any(cell for cell in row)] for t in doc.tables]

    # One table, a header row with a title column, one requirement per row.
    for table, rows in zip(doc.tables, rows_of, strict=True):
        if len(rows) < 3:
            continue
        header = rows[0]
        title_at = next(
            (k for k, cell in enumerate(header) if _key(cell.rstrip(":")) in _TITLE_KEYS), None
        )
        # A header row names columns ("Job Title | Location"); a key/value row doesn't.
        labels = sum(1 for cell in header if _key(cell.rstrip(":")) in _FIELD_KEYS)
        if title_at is None or labels < 2:
            continue
        data = [row for row in rows[1:] if len(row) > title_at and row[title_at]]
        if len(data) < 2:
            continue
        requirements = []
        for row in data[:MAX_PARTS]:
            pairs = [
                (header[k].rstrip(":"), cell)
                for k, cell in enumerate(row)
                if cell and k < len(header)
            ]
            location = next((v for k, v in pairs if _key(k) in _LOCATION_KEYS), None)
            requirements.append(
                Requirement(row[title_at], location, "\n".join(f"{k}: {v}" for k, v in pairs))
            )
        return SplitResult(
            requirements, "table", _cap(stream_text(stream[: table["start"]])),
            _cap(stream_text(stream[table["end"] :])),
        )  # fmt: skip

    # Several two-column tables, each describing one requirement.
    described = []
    for table, rows in zip(doc.tables, rows_of, strict=True):
        pairs = [
            (row[0].rstrip(":"), row[1]) for row in rows if len(row) >= 2 and row[0] and row[1]
        ]
        title = next((v for k, v in pairs if _key(k) in _TITLE_KEYS), None)
        if title and len(pairs) >= 2:
            described.append((table, title, pairs))
    if len(described) >= 2:
        requirements = [
            Requirement(
                title,
                next((v for k, v in pairs if _key(k) in _LOCATION_KEYS), None),
                "\n".join(f"{k}: {v}" for k, v in pairs),
            )
            for _, title, pairs in described[:MAX_PARTS]
        ]
        return SplitResult(
            requirements, "tables", _cap(stream_text(stream[: described[0][0]["start"]])),
            _cap(stream_text(stream[described[-1][0]["end"] :])),
        )  # fmt: skip
    return None


def split_email(text: str, html: str | None = None) -> SplitResult:
    if html:
        tabled = _by_tables(html)
        if tabled:
            return tabled
    lines = clean_lines(text if text.strip() else html_text(html or ""))
    footer_at = _footer_start(lines)
    body, footer = lines[:footer_at], lines[footer_at:]

    for rule, find in (
        ("fields", _by_fields),
        ("numbered", _by_numbers),
        ("separators", _by_separators),
    ):
        found = find(body)
        if found is None:
            continue
        starts, titles = found
        # _by_separators marks the end of the last requirement with one more start.
        ends = [
            *starts[1 : len(titles)],
            starts[len(titles)] if len(starts) > len(titles) else len(body),
        ]
        tail = body[ends[-1] :]
        requirements = []
        for start, end, title in list(zip(starts, ends, titles, strict=False))[:MAX_PARTS]:
            block = body[start:end]
            location = _first_value(block, _LOCATION_KEYS)
            requirements.append(Requirement(title or None, location, _join(block)))
        return SplitResult(
            requirements, rule, _cap(_join(body[: starts[0]])), _cap(_join(tail + footer))
        )

    return SplitResult(
        [
            Requirement(
                _first_value(body, _TITLE_KEYS), _first_value(body, _LOCATION_KEYS), _join(lines)
            )
        ],
        None,
        "",
        "",
    )
