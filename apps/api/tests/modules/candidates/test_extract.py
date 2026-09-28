import io
import zipfile

import pytest
from docx import Document

from app.modules.candidates import extract
from tests.modules.candidates.helpers import docx_bytes, pdf_bytes

TEXT = "Jane Doe\njane@example.com\nSenior Software Engineer at Northwind Labs\nSkills: Python, SQL"


def test_the_file_type_comes_from_the_bytes_not_the_name():
    assert extract.check_resume_file("resume.txt", pdf_bytes(TEXT)).kind == "pdf"
    checked = extract.check_resume_file("../../etc/cv.docx", docx_bytes(TEXT))
    assert (checked.kind, checked.filename) == ("docx", "cv.docx")
    assert checked.content_type == extract.CONTENT_TYPES["docx"]


@pytest.mark.parametrize(
    "data,message",
    [
        (b"", "empty"),
        (b"just some text pretending to be a pdf", "Only PDF and Word"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100, ".doc"),
        (b"PK\x03\x04not really a zip", "Only PDF and Word"),
    ],
)
def test_unsupported_files_are_rejected_with_a_reason(data, message):
    with pytest.raises(extract.UnsupportedFileError, match=message):
        extract.check_resume_file("resume.pdf", data)


def test_files_over_10_mb_are_rejected():
    with pytest.raises(extract.UnsupportedFileError, match="10 MB"):
        extract.check_resume_file("big.pdf", b"%PDF-1.4" + b"0" * extract.MAX_RESUME_BYTES)


def test_pdf_text_is_extracted():
    text = extract.extract_text(pdf_bytes(TEXT), "pdf")
    assert "jane@example.com" in text
    assert "Northwind Labs" in text


def test_docx_text_includes_tables_and_the_page_header():
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Jane Doe | jane@example.com"
    document.add_paragraph("Senior Software Engineer at Northwind Labs, 2019 to Present")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Skills"
    table.rows[0].cells[1].text = "Python, PostgreSQL, Kubernetes"
    buffer = io.BytesIO()
    document.save(buffer)

    text = extract.extract_text(buffer.getvalue(), "docx")
    assert text.index("jane@example.com") < text.index("Northwind Labs")
    assert "Kubernetes" in text


def test_a_scanned_pdf_without_text_fails_with_an_explanation():
    with pytest.raises(extract.ExtractionError, match="scanned"):
        extract.extract_text(pdf_bytes(""), "pdf")


def test_a_damaged_pdf_fails_cleanly():
    with pytest.raises(extract.ExtractionError, match="damaged"):
        extract.extract_text(b"%PDF-1.4\n1 0 obj << broken", "pdf")


def test_zip_bombs_are_refused():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "<w:document/>")
        archive.writestr("word/padding.bin", b"\0" * (extract.MAX_DOCX_UNCOMPRESSED_BYTES + 1))
    with pytest.raises(extract.ExtractionError, match="too large"):
        extract.extract_text(buffer.getvalue(), "docx")


def test_extracted_text_is_cleaned_and_capped():
    text = extract.clean_extracted_text("Jane\x00 Doe \r\n\r\n\r\n\r\nPython" + "x" * 70_000)
    assert text.startswith("Jane Doe\n\nPython")
    assert len(text) == extract.MAX_TEXT_CHARS


def test_display_names_lose_paths_and_control_characters():
    assert extract.safe_filename("C:\\Users\\x\\Resume\u202e.pdf") == "Resume.pdf"
    assert extract.safe_filename(None, "docx") == "resume.docx"
    assert len(extract.safe_filename("a" * 300 + ".pdf")) <= 255
