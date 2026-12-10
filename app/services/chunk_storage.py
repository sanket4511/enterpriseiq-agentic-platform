
from uuid import UUID, uuid4

from sqlalchemy.dialects.postgresql import insert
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
    Persist document chunks using PostgreSQL UPSERT.

    Repeated insertion of the same document_id and chunk_index
    updates the existing chunk instead of creating duplicates.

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

        if (
            not isinstance(chunk_index, int)
            or isinstance(chunk_index, bool)
            or chunk_index < 0
        ):
            raise ValueError("Invalid chunk_index")

        if (
            not isinstance(start_index, int)
            or isinstance(start_index, bool)
            or start_index < 0
        ):
            raise ValueError("Invalid start_index")

        if chunk_index in seen_indexes:
            raise ValueError("Duplicate chunk_index in batch")

        if not chunk.content.strip():
            raise ValueError("Chunk content cannot be empty")

        seen_indexes.add(chunk_index)

        records.append(
            {
                "id": uuid4(),
                "tenant_id": tenant_id,
                "document_id": document_id,
                "chunk_index": chunk_index,
                "content": chunk.content,
                "start_index": start_index,
                "chunk_metadata": dict(metadata),
            }
        )

    statement = insert(DocumentChunk).values(records)

    upsert_statement = (
        statement.on_conflict_do_update(
            index_elements=[
                DocumentChunk.document_id,
                DocumentChunk.chunk_index,
            ],
            set_={
                "content": statement.excluded.content,
                "start_index": statement.excluded.start_index,
                "chunk_metadata": statement.excluded.chunk_metadata,
            },
        )
        .returning(DocumentChunk)
        .execution_options(populate_existing=True)
    )

    try:
        async with db.begin_nested():
            result = await db.execute(upsert_statement)
            stored_chunks = list(result.scalars().all())

    except IntegrityError as exc:
        raise ChunkStorageError(
            "Unable to persist document chunks"
        ) from exc

    return stored_chunks
