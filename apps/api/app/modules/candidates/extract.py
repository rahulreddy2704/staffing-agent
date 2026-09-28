"""Resume files: type checks and text extraction (PDF via pypdf, DOCX via python-docx).

The file type comes from the bytes, not the filename or the browser's content type. Limits
keep one upload from exhausting the worker: file size, PDF pages, DOCX uncompressed size
(zip bombs) and the length of the extracted text.
"""

import io
import logging
import re
import zipfile
from dataclasses import dataclass
from typing import Literal

logger = logging.getLogger(__name__)

MAX_RESUME_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 20
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_DOCX_ENTRIES = 2_000
MAX_TEXT_CHARS = 60_000
MIN_TEXT_CHARS = 50

FileKind = Literal["pdf", "docx"]
CONTENT_TYPES: dict[FileKind, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class UnsupportedFileError(ValueError):
    """The upload isn't a resume file we accept. The message is shown to the user."""


class ExtractionError(ValueError):
    """The file couldn't be read as text. The message is shown to the user."""


@dataclass(frozen=True, slots=True)
class CheckedFile:
    kind: FileKind
    content_type: str
    filename: str


def safe_filename(filename: str | None, kind: FileKind | None = None) -> str:
    """A display name without paths or control characters, at most 255 characters."""
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f\x7f‪-‮⁦-⁩]", "", name).strip()
    if not name:
        name = f"resume.{kind}" if kind else "file"
    if len(name) > 255:
        stem, dot, ext = name.rpartition(".")
        name = f"{stem[: 250 - len(ext)]}.{ext}" if dot and len(ext) <= 5 else name[:255]
    return name


def detect_kind(data: bytes) -> FileKind | None:
    if data[:1024].lstrip().startswith(b"%PDF-") or b"%PDF-" in data[:1024]:
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "word/document.xml" in archive.namelist():
                    return "docx"
        except zipfile.BadZipFile:
            return None
    return None


def check_resume_file(filename: str | None, data: bytes) -> CheckedFile:
    if not data:
        raise UnsupportedFileError("The file is empty.")
    if len(data) > MAX_RESUME_BYTES:
        raise UnsupportedFileError("The file is larger than 10 MB.")
    kind = detect_kind(data)
    if kind is None:
        if data.startswith(b"\xd0\xcf\x11\xe0"):
            raise UnsupportedFileError(
                "Old Word (.doc) files aren't supported. Save it as .docx or PDF."
            )
        raise UnsupportedFileError("Only PDF and Word (.docx) files are supported.")
    return CheckedFile(
        kind=kind, content_type=CONTENT_TYPES[kind], filename=safe_filename(filename, kind)
    )


def clean_extracted_text(text: str) -> str:
    # Postgres text can't hold NUL; collapse runs of spaces but keep line structure.
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\f\v ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_TEXT_CHARS]


def extract_text(data: bytes, kind: FileKind) -> str:
    text = _extract_pdf(data) if kind == "pdf" else _extract_docx(data)
    text = clean_extracted_text(text)
    if len(text) < MIN_TEXT_CHARS:
        if kind == "pdf":
            raise ExtractionError(
                "No text found in this PDF. It may be a scanned image; OCR isn't supported yet."
            )
        raise ExtractionError("No text found in this document.")
    return text


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # An empty user password is common ("owner-locked" PDFs); anything else is locked.
            try:
                if not reader.decrypt(""):
                    raise ExtractionError("This PDF is password-protected.")
            except (NotImplementedError, PdfReadError):
                raise ExtractionError("This PDF is password-protected.") from None
        pages = []
        for page in reader.pages[:MAX_PDF_PAGES]:
            pages.append(page.extract_text() or "")
        return "\n\n".join(pages)
    except ExtractionError:
        raise
    except Exception as exc:  # pypdf raises many types on malformed files
        logger.info("pdf extraction failed: %s", type(exc).__name__)
        raise ExtractionError("This PDF couldn't be read. It may be damaged.") from None


def _extract_docx(data: bytes) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if (
                len(infos) > MAX_DOCX_ENTRIES
                or sum(i.file_size for i in infos) > MAX_DOCX_UNCOMPRESSED_BYTES
            ):
                raise ExtractionError("This document is too large to read.")
        document = Document(io.BytesIO(data))
    except ExtractionError:
        raise
    except Exception as exc:
        logger.info("docx extraction failed: %s", type(exc).__name__)
        raise ExtractionError("This Word document couldn't be read. It may be damaged.") from None

    lines: list[str] = []

    def add_block(block: Paragraph | Table) -> None:
        if isinstance(block, Paragraph):
            if block.text.strip():
                lines.append(block.text)
            return
        for row in block.rows:
            cells: list[str] = []
            for cell in row.cells:
                # Merged cells repeat; keep each distinct cell once per row.
                text = "\n".join(p.text for p in cell.paragraphs if p.text.strip())
                if text and text not in cells:
                    cells.append(text)
                for nested in cell.tables:
                    add_block(nested)
            if cells:
                lines.append("\n".join(cells))

    # Contact details often sit in the page header, which python-docx keeps separately.
    seen_headers: set[str] = set()
    for section in document.sections:
        for part in (section.header, section.first_page_header):
            if part is None or part.is_linked_to_previous:
                continue
            for block in part.iter_inner_content():
                before = len(lines)
                add_block(block)
                new = "\n".join(lines[before:])
                if new in seen_headers:
                    del lines[before:]
                seen_headers.add(new)
    for block in document.iter_inner_content():
        add_block(block)
    return "\n".join(lines)
