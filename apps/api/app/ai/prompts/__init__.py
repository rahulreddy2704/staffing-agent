"""Versioned prompt files.

Each prompt is a Markdown file in this directory with a small header:

    ---
    name: resume_parse
    version: 3
    ---
    You are extracting structured data from a resume...

Bump `version` whenever the text changes. The prompt id (`resume_parse@v3`) is logged with
every LLM call, so any output can be traced back to the exact prompt that produced it.
Placeholders use `$name` syntax (string.Template), which leaves JSON braces alone.
"""

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).parent
_NAME = re.compile(r"[a-z0-9_]+")


class PromptFormatError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Prompt:
    name: str
    version: int
    text: str

    @property
    def id(self) -> str:
        return f"{self.name}@v{self.version}"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()

    def render(self, **values: object) -> str:
        """Fill `$placeholders`. Raises KeyError if one is missing."""
        return Template(self.text).substitute({k: str(v) for k, v in values.items()})


def parse_prompt(raw: str, *, expected_name: str | None = None) -> Prompt:
    lines = raw.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != "---":
        raise PromptFormatError("prompt file must start with a '---' header")
    try:
        end = next(i for i, line in enumerate(lines[1:], start=1) if line.strip() == "---")
    except StopIteration:
        raise PromptFormatError("prompt header is not closed with '---'") from None

    header: dict[str, str] = {}
    for line in lines[1:end]:
        key, sep, value = line.partition(":")
        if not sep:
            raise PromptFormatError(f"bad header line: {line!r}")
        header[key.strip()] = value.strip()

    name = header.get("name", "")
    if not _NAME.fullmatch(name):
        raise PromptFormatError("header needs a lowercase `name`")
    if expected_name is not None and name != expected_name:
        raise PromptFormatError(f"file is named {expected_name!r} but its header says {name!r}")
    try:
        version = int(header.get("version", ""))
    except ValueError:
        raise PromptFormatError("header needs an integer `version`") from None
    if version < 1:
        raise PromptFormatError("`version` starts at 1")

    text = "\n".join(lines[end + 1 :]).strip()
    if not text:
        raise PromptFormatError("prompt text is empty")
    return Prompt(name=name, version=version, text=text)


@lru_cache
def load_prompt(name: str, directory: Path = PROMPTS_DIR) -> Prompt:
    if not _NAME.fullmatch(name):
        raise ValueError(f"invalid prompt name {name!r}")
    raw = (directory / f"{name}.md").read_text(encoding="utf-8")
    return parse_prompt(raw, expected_name=name)
