
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_chunk import DocumentChunk
from app.services.text_processing import TextChunk


class ChunkStorageError(Exception):
    """Raised when document chunks cannot be persisted."""


async def store_document_chunks(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
    chunks: list[TextChunk],
) -> list[DocumentChunk]:
    """
    Persist document chunks in a single atomic batch.

    The caller is responsible for committing the outer transaction.
    """

    if not chunks:
        raise ValueError("Cannot store an empty chunk list")

    records = []
    seen_indexes = set()

    for chunk in chunks:
        metadata = chunk.metadata

        if metadata.get("tenant_id") != str(tenant_id):
            raise ValueError("Chunk tenant_id does not match")

        if metadata.get("document_id") != str(document_id):
            raise ValueError("Chunk document_id does not match")

        chunk_index = metadata.get("chunk_index")
        start_index = metadata.get("start_index")

        if not isinstance(chunk_index, int) or chunk_index < 0:
            raise ValueError("Invalid chunk_index")

        if not isinstance(start_index, int) or start_index < 0:
            raise ValueError("Invalid start_index")

        if chunk_index in seen_indexes:
            raise ValueError("Duplicate chunk_index in batch")

        if not chunk.content.strip():
            raise ValueError("Chunk content cannot be empty")

        seen_indexes.add(chunk_index)

        records.append(
            DocumentChunk(
                tenant_id=tenant_id,
                document_id=document_id,
                chunk_index=chunk_index,
                content=chunk.content,
                start_index=start_index,
                chunk_metadata=dict(metadata),
            )
        )

    try:
        async with db.begin_nested():
            db.add_all(records)
            await db.flush()

    except IntegrityError as exc:
        raise ChunkStorageError(
            "Unable to persist document chunks"
        ) from exc

    return records
