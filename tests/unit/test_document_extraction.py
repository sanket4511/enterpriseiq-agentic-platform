
import pytest
from docx import Document as DocxDocument

import app.services.document_extraction as extraction


def test_extract_txt_success(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("EnterpriseIQ document", encoding="utf-8")

    result = extraction.extract_document(file_path)

    assert result == "EnterpriseIQ document"


def test_extract_docx_success(tmp_path):
    file_path = tmp_path / "sample.docx"

    document = DocxDocument()
    document.add_paragraph("EnterpriseIQ DOCX content")
    document.add_paragraph("Second paragraph")
    document.save(file_path)

    result = extraction.extract_document(file_path)

    assert "EnterpriseIQ DOCX content" in result
    assert "Second paragraph" in result


def test_extract_pdf_success(tmp_path, monkeypatch):
    file_path = tmp_path / "sample.pdf"
    file_path.write_bytes(b"mock pdf")

    class FakePage:
        def extract_text(self):
            return "EnterpriseIQ PDF content"

    class FakeReader:
        is_encrypted = False
        pages = [FakePage()]

    monkeypatch.setattr(
        extraction,
        "PdfReader",
        lambda path: FakeReader()
    )

    result = extraction.extract_document(file_path)

    assert result == "EnterpriseIQ PDF content"


def test_extract_encrypted_pdf_rejected(tmp_path, monkeypatch):
    file_path = tmp_path / "encrypted.pdf"
    file_path.write_bytes(b"mock pdf")

    class FakeReader:
        is_encrypted = True

    monkeypatch.setattr(
        extraction,
        "PdfReader",
        lambda path: FakeReader()
    )

    with pytest.raises(
        extraction.DocumentExtractionError,
        match="Encrypted PDF"
    ):
        extraction.extract_document(file_path)


def test_unsupported_file_format_rejected(tmp_path):
    file_path = tmp_path / "sample.xlsx"
    file_path.write_text("test")

    with pytest.raises(
        extraction.DocumentExtractionError,
        match="Unsupported document format"
    ):
        extraction.extract_document(file_path)


def test_missing_file_rejected(tmp_path):
    file_path = tmp_path / "missing.txt"

    with pytest.raises(
        extraction.DocumentExtractionError,
        match="Document file not found"
    ):
        extraction.extract_document(file_path)


def test_empty_txt_rejected(tmp_path):
    file_path = tmp_path / "empty.txt"
    file_path.write_text("", encoding="utf-8")

    with pytest.raises(
        extraction.DocumentExtractionError,
        match="No extractable text"
    ):
        extraction.extract_document(file_path)


def test_pdf_without_extractable_text_rejected(tmp_path, monkeypatch):
    file_path = tmp_path / "image_only.pdf"
    file_path.write_bytes(b"mock pdf")

    class FakePage:
        def extract_text(self):
            return ""

    class FakeReader:
        is_encrypted = False
        pages = [FakePage()]

    monkeypatch.setattr(
        extraction,
        "PdfReader",
        lambda path: FakeReader()
    )

    with pytest.raises(
        extraction.DocumentExtractionError,
        match="No extractable text"
    ):
        extraction.extract_document(file_path)

def test_extract_csv_success(tmp_path):
    file_path = tmp_path / "sales.csv"

    file_path.write_text(
        "Product,Revenue\nLaptop,50000\nMobile,30000\n",
        encoding="utf-8"
    )

    result = extraction.extract_document(file_path)

    assert "Product | Revenue" in result
    assert "Laptop | 50000" in result
    assert "Mobile | 30000" in result


def test_extract_docx_table_success(tmp_path):
    file_path = tmp_path / "report.docx"

    document = DocxDocument()
    document.add_paragraph("Quarterly Sales Report")

    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Product"
    table.cell(0, 1).text = "Revenue"
    table.cell(1, 0).text = "Laptop"
    table.cell(1, 1).text = "50000"

    document.save(file_path)

    result = extraction.extract_document(file_path)

    assert "Quarterly Sales Report" in result
    assert "Product | Revenue" in result
    assert "Laptop | 50000" in result

def test_extract_txt_from_blob_using_original_filename(tmp_path):
    # Simulate the physical storage format used by LocalStorage.
    file_path = tmp_path / "document.blob"

    expected_text = "EnterpriseIQ document stored as a blob file"

    file_path.write_text(
        expected_text,
        encoding="utf-8",
    )

    # The extractor must use the original uploaded filename.
    result = extraction.extract_document(
        file_path,
        original_filename="document.txt",
    )

    assert result == expected_text
