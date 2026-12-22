
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.document_extraction import extract_document
from app.services.text_processing import (
    clean_text,
    chunk_text,
    TextChunk,
)
from app.services.chunk_storage import (
    store_document_chunks,
)


@dataclass(frozen=True)
class IngestionResult:
    document_id: UUID
    tenant_id: UUID
    total_characters: int
    total_chunks: int
    chunks: list[TextChunk]


@dataclass(frozen=True)
class PersistentIngestionResult:
    document_id: UUID
    tenant_id: UUID
    total_characters: int
    total_chunks: int
    chunks: list[TextChunk]
    stored_chunk_ids: list[UUID]


def ingest_document_file(
    file_path: Path,
    document_id: UUID,
    tenant_id: UUID,
    original_filename: str | None = None,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
) -> IngestionResult:
    """Extract, clean and chunk a document."""

    extracted_text = extract_document(
        file_path,
        original_filename=original_filename,
    )

    cleaned_text = clean_text(extracted_text)

    if not cleaned_text:
        raise ValueError("Document contains no usable text")

    chunks = chunk_text(
        text=cleaned_text,
        document_id=document_id,
        tenant_id=tenant_id,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )

    return IngestionResult(
        document_id=document_id,
        tenant_id=tenant_id,
        total_characters=len(cleaned_text),
        total_chunks=len(chunks),
        chunks=chunks,
    )


async def ingest_and_store_document(
    db: AsyncSession,
    file_path: Path,
    document_id: UUID,
    tenant_id: UUID,
    original_filename: str | None = None,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
) -> PersistentIngestionResult:
    """
    Extract, clean, chunk and persist a document.

    The caller owns the outer database transaction and must commit it.
    """

    ingestion_result = ingest_document_file(
        file_path=file_path,
        document_id=document_id,
        tenant_id=tenant_id,
        original_filename=original_filename,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )

    stored_chunks = await store_document_chunks(
        db=db,
        tenant_id=tenant_id,
        document_id=document_id,
        chunks=ingestion_result.chunks,
    )

    return PersistentIngestionResult(
        document_id=document_id,
        tenant_id=tenant_id,
        total_characters=ingestion_result.total_characters,
        total_chunks=ingestion_result.total_chunks,
        chunks=ingestion_result.chunks,
        stored_chunk_ids=[chunk.id for chunk in stored_chunks],
    )
