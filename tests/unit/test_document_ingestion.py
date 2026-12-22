
from uuid import uuid4

import pytest

from app.services.document_ingestion import ingest_document_file
from app.services.document_extraction import DocumentExtractionError


def test_ingest_txt_document_success(tmp_path):
    file_path = tmp_path / "enterpriseiq.txt"

    file_path.write_text(
        "EnterpriseIQ is an enterprise AI platform.\n\n"
        "It supports research and decision intelligence.",
        encoding="utf-8",
    )

    document_id = uuid4()
    tenant_id = uuid4()

    result = ingest_document_file(
        file_path=file_path,
        document_id=document_id,
        tenant_id=tenant_id,
    )

    assert result.document_id == document_id
    assert result.tenant_id == tenant_id
    assert result.total_characters > 0
    assert result.total_chunks >= 1

    assert result.chunks[0].metadata["document_id"] == str(document_id)
    assert result.chunks[0].metadata["tenant_id"] == str(tenant_id)


def test_ingest_document_creates_multiple_chunks(tmp_path):
    file_path = tmp_path / "large.txt"

    file_path.write_text(
        "Enterprise AI research and decision intelligence. " * 100,
        encoding="utf-8",
    )

    result = ingest_document_file(
        file_path=file_path,
        document_id=uuid4(),
        tenant_id=uuid4(),
        chunk_size=200,
        chunk_overlap=40,
    )

    assert result.total_chunks > 1
    assert result.total_chunks == len(result.chunks)

    indexes = [
        chunk.metadata["chunk_index"]
        for chunk in result.chunks
    ]

    assert indexes == list(range(result.total_chunks))


def test_ingest_unsupported_document_rejected(tmp_path):
    file_path = tmp_path / "report.xlsx"
    file_path.write_text("Unsupported format")

    with pytest.raises(
        DocumentExtractionError,
        match="Unsupported document format",
    ):
        ingest_document_file(
            file_path=file_path,
            document_id=uuid4(),
            tenant_id=uuid4(),
        )


def test_ingest_missing_document_rejected(tmp_path):
    file_path = tmp_path / "missing.txt"

    with pytest.raises(
        DocumentExtractionError,
        match="Document file not found",
    ):
        ingest_document_file(
            file_path=file_path,
            document_id=uuid4(),
            tenant_id=uuid4(),
        )

def test_ingest_blob_using_original_filename(tmp_path):
    file_path = tmp_path / "enterpriseiq.blob"

    expected_text = (
        "EnterpriseIQ is an enterprise AI platform. "
        "It supports research and decision intelligence."
    )

    file_path.write_text(
        expected_text,
        encoding="utf-8",
    )

    document_id = uuid4()
    tenant_id = uuid4()

    result = ingest_document_file(
        file_path=file_path,
        document_id=document_id,
        tenant_id=tenant_id,
        original_filename="enterpriseiq.txt",
    )

    assert result.document_id == document_id
    assert result.tenant_id == tenant_id
    assert result.total_characters > 0
    assert result.total_chunks >= 1

    combined_text = " ".join(
        chunk.content for chunk in result.chunks
    )

    assert "EnterpriseIQ" in combined_text
    assert "decision intelligence" in combined_text
