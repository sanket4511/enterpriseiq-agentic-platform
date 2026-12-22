
import csv
from pathlib import Path

from docx import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader


class DocumentExtractionError(Exception):
    """Raised when document text extraction fails."""


def extract_txt(file_path: Path) -> str:
    try:
        return file_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise DocumentExtractionError(
            "Unable to extract text from TXT file"
        ) from exc


def extract_pdf(file_path: Path) -> str:
    try:
        reader = PdfReader(str(file_path))

        if reader.is_encrypted:
            raise DocumentExtractionError(
                "Encrypted PDF files are not supported"
            )

        pages = [
            page.extract_text() or ""
            for page in reader.pages
        ]

        return "\n\n".join(pages)

    except DocumentExtractionError:
        raise
    except Exception as exc:
        raise DocumentExtractionError(
            "Unable to extract text from PDF file"
        ) from exc


def extract_docx(file_path: Path) -> str:
    try:
        document = DocxDocument(str(file_path))
        content = []

        for element in document.iter_inner_content():
            if isinstance(element, Paragraph):
                if element.text.strip():
                    content.append(element.text)

            elif isinstance(element, Table):
                for row in element.rows:
                    cells = [
                        cell.text.strip()
                        for cell in row.cells
                    ]
                    content.append(" | ".join(cells))

        return "\n".join(content)

    except Exception as exc:
        raise DocumentExtractionError(
            "Unable to extract text from DOCX file"
        ) from exc


def extract_csv(file_path: Path) -> str:
    try:
        rows = []

        with file_path.open(
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as csv_file:
            reader = csv.reader(csv_file)

            for row in reader:
                if any(cell.strip() for cell in row):
                    rows.append(
                        " | ".join(cell.strip() for cell in row)
                    )

        return "\n".join(rows)

    except (OSError, UnicodeError, csv.Error) as exc:
        raise DocumentExtractionError(
            "Unable to extract text from CSV file"
        ) from exc


def extract_document(
    file_path: Path,
    original_filename: str | None = None,
) -> str:

    if not file_path.exists() or not file_path.is_file():
        raise DocumentExtractionError("Document file not found")

    # Use the original filename when physical storage uses .blob.
    source_name = original_filename or file_path.name
    extension = Path(source_name).suffix.lower()

    extractors = {
        ".txt": extract_txt,
        ".pdf": extract_pdf,
        ".docx": extract_docx,
        ".csv": extract_csv,
    }

    extractor = extractors.get(extension)

    if extractor is None:
        raise DocumentExtractionError(
            f"Unsupported document format: {extension}"
        )

    text = extractor(file_path)

    if not text.strip():
        raise DocumentExtractionError(
            "No extractable text found in document"
        )

    return text
