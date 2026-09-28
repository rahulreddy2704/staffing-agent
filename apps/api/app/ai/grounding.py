"""Grounding: checking that values an LLM extracted actually appear in the source text.

Rule 6 says never invent candidate experience; the same holds for job requirements. Every
parser that extracts facts from a document runs its output through SourceText and drops
what isn't there. Comparisons ignore case, accents, spacing and punctuation, because text
extracted from PDFs and emails is messy ("Kuber-\\nnetes", "NodeJS" for "Node.js").
"""

import re
import unicodedata


def ascii_fold(value: str) -> str:
    """'José Hernández' -> 'Jose Hernandez'."""
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def squash(value: str) -> str:
    """Lowercase ASCII letters and digits only."""
    return re.sub(r"[^a-z0-9]", "", ascii_fold(value).lower())


class SourceText:
    def __init__(self, text: str) -> None:
        self.text = text
        self.squashed = squash(text)
        self.lowered = ascii_fold(text).lower()

    def has(self, value: str | None) -> bool:
        """The value appears in the text, ignoring case, accents, spacing and punctuation."""
        if not value:
            return False
        needle = squash(value)
        return bool(needle) and needle in self.squashed

    def has_word(self, value: str) -> bool:
        """The value appears as a whole word (for short values like state codes)."""
        return re.search(rf"\b{re.escape(ascii_fold(value).lower())}\b", self.lowered) is not None
