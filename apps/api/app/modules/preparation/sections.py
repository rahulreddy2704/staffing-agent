"""The base resume as numbered pieces, so every line of a tailored resume points at its source.

No AI here. The resume text (C1 kept it) is split into sections by their headings; each role
from the parsed work history is found in the experience section by its company or title, and
the lines under it become bullets. Pieces get stable ids:

    s0, s1 ...       summary points
    r0b0, r0b1 ...   bullets of the first (most recent) role; r0env its "Environment:" line
    p0, p0b0 ...     projects and their bullets

Titles, employers, dates, education and certifications come from the parse, never from the
text or a model, so tailoring can't change them. Resumes vary: a role whose company and title
can't be found in the text simply has no bullets.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from app.ai.grounding import SourceText, ascii_fold, squash
from app.modules.candidates.models import Candidate, CandidateResume

_HEADINGS: dict[str, tuple[str, ...]] = {
    "summary": (
        "summary", "professional summary", "profile", "professional profile", "career summary",
        "objective", "career objective", "about me", "overview", "executive summary",
        "summary of qualifications", "qualifications summary", "career highlights",
        "professional overview", "experience summary",
    ),
    "skills": (
        "skills", "technical skills", "key skills", "core skills", "core competencies",
        "competencies", "areas of expertise", "expertise", "technologies", "skill set",
        "technical proficiencies", "technical expertise", "tools and technologies",
        "skills and abilities", "it skills", "technical summary", "skills summary",
    ),
    "experience": (
        "experience", "work experience", "professional experience", "employment history",
        "employment", "work history", "career history", "relevant experience",
        "professional history", "project experience", "experience details",
    ),
    "projects": ("projects", "key projects", "academic projects", "selected projects"),
    "education": (
        "education", "education and training", "academic background", "academic qualifications",
        "educational qualifications", "education and certifications",
    ),
    "certifications": (
        "certifications", "certificates", "certification", "licenses",
        "licenses and certifications", "certifications and licenses",
        "professional certifications", "credentials",
    ),
    "other": (
        "contact", "contact information", "languages", "awards", "honors", "publications",
        "volunteer", "volunteering", "interests", "references", "additional information",
        "personal details", "achievements", "accomplishments", "training", "activities",
        "personal information", "personal info", "personal data",
        "declaration", "hobbies", "hobbies and interests", "passport details",
    ),
}  # fmt: skip
_HEADING_KIND = {name: kind for kind, names in _HEADINGS.items() for name in names}

_MARKER = re.compile(r"^(?:[•●▪◦‣∙·■□➢➤►▸✓✔*\-–—>]|o(?=\s)|\d{1,2}[.)](?=\s))\s*")
_LABEL_ONLY = re.compile(
    r"^(?:roles?\s*(?:and|&)\s*)?(?:responsibilities|duties|key achievements|achievements)\s*:?$",
    re.I,
)
_ENVIRONMENT = re.compile(
    r"^(?:environment|technologies|technology stack|tech stack|tools used|technologies used)"
    r"\s*:\s*(.*)$",
    re.I,
)
_HEADER_LABEL = re.compile(r"^(?:client|role|title|position|duration|location|company)\s*:", re.I)
_DATE = re.compile(r"\b(?:19|20)\d{2}\b|\bpresent\b|\bcurrent\b|\btill date\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
_WORDLIKE = re.compile(r"[A-Za-z0-9]")
_MIN_WORDS = 2


@dataclass(frozen=True, slots=True)
class Piece:
    id: str
    text: str


@dataclass(frozen=True, slots=True)
class Role:
    index: int
    title: str | None
    company: str | None
    location: str | None
    start_date: str | None
    end_date: str | None
    is_current: bool
    bullets: tuple[Piece, ...] = ()
    environment: Piece | None = None

    @property
    def label(self) -> str:
        return " at ".join(part for part in (self.title, self.company) if part) or "Role"


@dataclass(frozen=True, slots=True)
class Project:
    id: str
    name: str | None
    bullets: tuple[Piece, ...] = ()


@dataclass(frozen=True)
class BaseResume:
    resume_id: str
    name: str
    title: str | None
    location: str | None
    summary: tuple[Piece, ...]
    skills: tuple[str, ...]
    roles: tuple[Role, ...]
    projects: tuple[Project, ...]
    education: tuple[dict[str, Any], ...]
    certifications: tuple[dict[str, Any], ...]
    text: str
    years_experience: float | None = None
    _pieces: dict[str, Piece] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        pieces = {piece.id: piece for piece in self.summary}
        for role in self.roles:
            pieces.update({bullet.id: bullet for bullet in role.bullets})
            if role.environment:
                pieces[role.environment.id] = role.environment
        for project in self.projects:
            if project.name:
                pieces[project.id] = Piece(project.id, project.name)
            pieces.update({bullet.id: bullet for bullet in project.bullets})
        self._pieces.update(pieces)

    def piece(self, piece_id: str) -> Piece | None:
        return self._pieces.get(piece_id)

    def role_of(self, piece_id: str) -> Role | None:
        match = re.fullmatch(r"r(\d+)(?:b\d+|env)", piece_id)
        if not match or int(match.group(1)) >= len(self.roles):
            return None
        return self.roles[int(match.group(1))]

    def project_of(self, piece_id: str) -> Project | None:
        match = re.fullmatch(r"p(\d+)(?:b\d+)?", piece_id)
        if not match or int(match.group(1)) >= len(self.projects):
            return None
        return self.projects[int(match.group(1))]


def _heading_key(value: str) -> str:
    text = ascii_fold(value).lower().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z ]", " ", text).split())


def heading(line: str) -> tuple[str, str] | None:
    """(section kind, text after "Heading:") when the line is a section heading."""
    if len(line) <= 50 and (kind := _HEADING_KIND.get(_heading_key(line))):
        return kind, ""
    head, sep, rest = line.partition(":")
    if sep and len(head) <= 40 and (kind := _HEADING_KIND.get(_heading_key(head))):
        return kind, rest.strip()
    return None


def split_sections(text: str) -> dict[str, list[str]]:
    """Non-empty lines grouped by section kind; lines before the first heading are "header"."""
    sections: dict[str, list[str]] = {}
    kind = "header"
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        found = heading(line)
        if found:
            kind, line = found
            if not line:
                continue
        sections.setdefault(kind, []).append(line)
    return sections


def _items(lines: list[str]) -> list[tuple[str, str]]:
    """Lines -> ("bullet" | "environment", text), joining wrapped lines."""
    has_markers = any(_MARKER.match(line) for line in lines)
    items: list[list[str]] = []
    for line in lines:
        if _LABEL_ONLY.match(line):
            continue
        marker = _MARKER.match(line)
        body = line[marker.end() :].strip() if marker else line
        if not body:
            continue
        env = _ENVIRONMENT.match(body)
        if env:
            items.append(["environment", env.group(1).strip()])
            continue
        previous = items[-1][1] if items else ""
        continues = bool(previous) and (
            (has_markers and not marker)
            or body[0].islower()
            or previous.endswith((",", "&", "-", " and", " or", " of", " the", " to", " with"))
        )
        if continues:
            items[-1][1] = f"{previous} {body}".strip()
        else:
            items.append(["bullet", body])
    return [(kind, text) for kind, text in items if len(text.split()) >= _MIN_WORDS]


def sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE.split(" ".join(text.split())) if part.strip()]


def _summary(lines: list[str], fallback: str | None) -> tuple[Piece, ...]:
    if any(_MARKER.match(line) for line in lines):
        points = [text for kind, text in _items(lines) if kind == "bullet"]
    else:
        points = sentences(" ".join(lines) if lines else (fallback or ""))
    return tuple(Piece(f"s{i}", point) for i, point in enumerate(points))


def _word_count(line: str) -> int:
    """Words, not separators: "Engineer | Acme, Dallas, TX | 2020 – 2024" has 6."""
    return sum(1 for token in line.split() if _WORDLIKE.search(token))


def _header_like(line: str) -> bool:
    return not _MARKER.match(line) and _word_count(line) <= 16


def _describes(line: str, role: dict[str, Any]) -> bool:
    """A line of the role's header block: its company, title, location, dates or a label."""
    if not _header_like(line):
        return False
    if _HEADER_LABEL.match(line):
        return True
    line_text = SourceText(line)
    if any(line_text.has(role.get(key)) for key in ("company", "title", "location")):
        return True
    return bool(_DATE.search(line)) and _word_count(line) <= 10 and not line.endswith(".")


def _is_anchor(line: str, value: str, role: dict[str, Any]) -> bool:
    """The line names the role (not a bullet that happens to mention the company): it also has
    a date, a label or another field of the role, or the name is most of the line."""
    line_text = SourceText(line)
    if not _header_like(line) or not line_text.has(value):
        return False
    others = [role.get(key) for key in ("company", "title", "location") if role.get(key) != value]
    return (
        bool(_DATE.search(line))
        or bool(_HEADER_LABEL.match(line))
        or any(line_text.has(other) for other in others)
        or len(squash(value)) >= 0.4 * len(line_text.squashed)
    )


def _anchor(lines: list[str], start: int, role: dict[str, Any]) -> int | None:
    for key in ("company", "title"):
        value = role.get(key)
        if not value:
            continue
        for index in range(start, len(lines)):
            if _is_anchor(lines[index], value, role):
                return index
    return None


def _role_spans(lines: list[str], history: list[dict[str, Any]]) -> list[tuple[int, int] | None]:
    """For each role: (first line after its header, where the next role's header starts)."""
    headers: list[tuple[int, int] | None] = []
    cursor = 0
    for role in history:
        anchor = _anchor(lines, cursor, role)
        if anchor is None:
            headers.append(None)
            continue
        start = anchor
        while start - 1 >= cursor and _describes(lines[start - 1], role):
            start -= 1
        end = anchor + 1
        while end < len(lines) and _describes(lines[end], role):
            end += 1
        headers.append((start, end))
        cursor = end
    spans: list[tuple[int, int] | None] = []
    for position, header in enumerate(headers):
        if header is None:
            spans.append(None)
            continue
        following = [h[0] for h in headers[position + 1 :] if h is not None]
        spans.append((header[1], following[0] if following else len(lines)))
    return spans


def _roles(lines: list[str], history: list[dict[str, Any]]) -> tuple[Role, ...]:
    roles = []
    for index, (entry, span) in enumerate(zip(history, _role_spans(lines, history), strict=True)):
        bullets: list[Piece] = []
        environment = None
        for kind, text in _items(lines[span[0] : span[1]]) if span else []:
            if kind == "environment":
                environment = Piece(f"r{index}env", text)
            else:
                bullets.append(Piece(f"r{index}b{len(bullets)}", text))
        roles.append(
            Role(
                index=index,
                title=entry.get("title"),
                company=entry.get("company"),
                location=entry.get("location"),
                start_date=entry.get("start_date"),
                end_date=entry.get("end_date"),
                is_current=bool(entry.get("is_current")),
                bullets=tuple(bullets),
                environment=environment,
            )
        )
    return tuple(roles)


def _projects(lines: list[str]) -> tuple[Project, ...]:
    projects: list[tuple[str | None, list[str]]] = []
    for line in lines:
        marker = _MARKER.match(line)
        is_name = not marker and len(line.split()) <= 10 and not line.endswith(".")
        if is_name and (not projects or projects[-1][1]):
            projects.append((line.rstrip(":"), []))
        else:
            if not projects:
                projects.append((None, []))
            projects[-1][1].append(line)
    result = []
    for index, (name, body) in enumerate(projects):
        texts = [text for kind, text in _items(body) if kind == "bullet"]
        bullets = tuple(Piece(f"p{index}b{i}", text) for i, text in enumerate(texts))
        result.append(Project(f"p{index}", name, bullets))
    return tuple(project for project in result if project.name or project.bullets)


def read_base_resume(candidate: Candidate, resume: CandidateResume) -> BaseResume:
    parsed = resume.parsed_json or {}
    text = resume.raw_text or ""
    sections = split_sections(text)
    history = [entry for entry in parsed.get("work_history") or [] if isinstance(entry, dict)]
    experience = sections.get("experience") or [
        line for kind, lines in sections.items() if kind in ("header", "other") for line in lines
    ]
    location = ", ".join(part for part in (candidate.city, candidate.state) if part) or None
    return BaseResume(
        resume_id=str(resume.id),
        name=candidate.full_name,
        title=candidate.title,
        location=location,
        summary=_summary(sections.get("summary", []), candidate.summary),
        skills=tuple(skill for skill in candidate.skills if skill.strip()),
        roles=_roles(experience, history),
        projects=_projects(sections.get("projects", [])),
        education=tuple(e for e in parsed.get("education") or [] if isinstance(e, dict)),
        certifications=tuple(c for c in parsed.get("certifications") or [] if isinstance(c, dict)),
        text=text,
        years_experience=(
            float(candidate.years_experience) if candidate.years_experience is not None else None
        ),
    )
