
from uuid import uuid4

import pytest

from app.services.text_processing import clean_text, chunk_text


def test_clean_text_normalizes_whitespace():
    raw_text = "  Hello   World  \r\n\r\n\r\n Next   Line  "

    result = clean_text(raw_text)

    assert result == "Hello World\n\nNext Line"


def test_clean_text_removes_null_characters():
    result = clean_text("Enterprise\x00IQ")

    assert result == "EnterpriseIQ"


def test_clean_text_rejects_non_string():
    with pytest.raises(TypeError, match="string"):
        clean_text(None)


def test_chunk_short_document():
    document_id = uuid4()
    tenant_id = uuid4()

    chunks = chunk_text(
        text="EnterpriseIQ short document",
        document_id=document_id,
        tenant_id=tenant_id,
    )

    assert len(chunks) == 1
    assert chunks[0].content == "EnterpriseIQ short document"
    assert chunks[0].metadata["chunk_index"] == 0


def test_chunk_text_respects_chunk_size():
    document_id = uuid4()
    tenant_id = uuid4()

    text = "A" * 2500

    chunks = chunk_text(
        text=text,
        document_id=document_id,
        tenant_id=tenant_id,
        chunk_size=1000,
        chunk_overlap=200,
    )

    assert len(chunks) > 1
    assert all(len(chunk.content) <= 1000 for chunk in chunks)


def test_chunk_text_has_overlap():
    document_id = uuid4()
    tenant_id = uuid4()

    text = "A" * 2500

    chunks = chunk_text(
        text=text,
        document_id=document_id,
        tenant_id=tenant_id,
        chunk_size=1000,
        chunk_overlap=200,
    )

    first = chunks[0]
    second = chunks[1]

    assert first.content[-200:] == second.content[:200]


def test_chunk_metadata_is_correct():
    document_id = uuid4()
    tenant_id = uuid4()

    chunks = chunk_text(
        text="EnterpriseIQ document content",
        document_id=document_id,
        tenant_id=tenant_id,
    )

    metadata = chunks[0].metadata

    assert metadata["document_id"] == str(document_id)
    assert metadata["tenant_id"] == str(tenant_id)
    assert metadata["chunk_index"] == 0
    assert metadata["start_index"] == 0


def test_chunk_indexes_are_sequential():
    document_id = uuid4()
    tenant_id = uuid4()

    chunks = chunk_text(
        text="A" * 2500,
        document_id=document_id,
        tenant_id=tenant_id,
        chunk_size=1000,
        chunk_overlap=200,
    )

    indexes = [
        chunk.metadata["chunk_index"]
        for chunk in chunks
    ]

    assert indexes == list(range(len(chunks)))


def test_empty_text_rejected():
    with pytest.raises(ValueError, match="empty text"):
        chunk_text(
            text="   ",
            document_id=uuid4(),
            tenant_id=uuid4(),
        )


@pytest.mark.parametrize(
    "chunk_size, chunk_overlap",
    [
        (0, 0),
        (-1, 0),
        (100, -1),
        (100, 100),
        (100, 150),
    ],
)
def test_invalid_chunk_configuration_rejected(
    chunk_size,
    chunk_overlap,
):
    with pytest.raises(ValueError):
        chunk_text(
            text="Some document content",
            document_id=uuid4(),
            tenant_id=uuid4(),
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
