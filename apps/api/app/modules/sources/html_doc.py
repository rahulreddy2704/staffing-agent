"""HTML email bodies as text for splitting: table cells separated by " | ", and each table's
rows with where the table sits in the text. No I/O here."""

import re
from html.parser import HTMLParser


class HtmlDoc(HTMLParser):
    """HTML as a text stream, plus each table's rows and where the table sits in the stream."""

    _BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.size = 0
        self.tables: list[dict] = []
        self._open: list[dict] = []
        self._skip = 0

    def _emit(self, text: str) -> None:
        self.parts.append(text)
        self.size += len(text)

    def handle_starttag(self, tag: str, attrs: object) -> None:
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag == "table":
            self._open.append({"rows": [], "row": None, "cell": None, "start": self.size})
        elif tag == "tr" and self._open:
            self._open[-1]["row"] = []
        elif tag in ("td", "th") and self._open:
            self._open[-1]["cell"] = []
        elif tag in self._BLOCK:
            self._emit("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head"):
            self._skip = max(0, self._skip - 1)
        elif tag in ("td", "th") and self._open and self._open[-1]["cell"] is not None:
            table = self._open[-1]
            if table["row"] is None:
                table["row"] = []
            table["row"].append(re.sub(r"\s+", " ", "".join(table["cell"])).strip())
            table["cell"] = None
            self._emit(" | ")
        elif tag == "tr" and self._open and self._open[-1]["row"] is not None:
            self._open[-1]["rows"].append(self._open[-1]["row"])
            self._open[-1]["row"] = None
            self._emit("\n")
        elif tag == "table" and self._open:
            table = self._open.pop()
            table["end"] = self.size
            self.tables.append(table)
            self._emit("\n")
        elif tag in self._BLOCK:
            self._emit("\n")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._open and self._open[-1]["cell"] is not None:
            self._open[-1]["cell"].append(data)
        self._emit(data)

    @property
    def text(self) -> str:
        return "".join(self.parts)


def stream_text(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"( \| )+\n", "\n", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


def html_text(html: str) -> str:
    """HTML body as text, table cells separated by " | " (an email without a text part)."""
    doc = HtmlDoc()
    doc.feed(html)
    doc.close()
    return stream_text(doc.text)
