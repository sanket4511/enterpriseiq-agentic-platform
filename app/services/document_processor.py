
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.document_ingestion import ingest_and_store_document
from app.services.document_management import transition_document_status
from app.storage.local_storage import LocalStorage


class DocumentProcessingError(Exception):
    """Raised when document processing fails."""


@dataclass(frozen=True)
class DocumentProcessingResult:
    document_id: UUID
    tenant_id: UUID
    total_characters: int
    total_chunks: int
    stored_chunk_ids: list[UUID]


async def process_document(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
) -> DocumentProcessingResult:
    """
    Process a queued document.

    Lifecycle:
        queued -> processing -> indexed

    On processing failure:
        processing -> failed
    """

    # Step 1: Atomically claim the queued document.
    document = await transition_document_status(
        db=db,
        tenant_id=tenant_id,
        document_id=document_id,
        expected_status="queued",
        new_status="processing",
    )

    storage_key = document.storage_key
    storage_provider = document.storage_provider

    # Step 2: Commit processing status before extraction.
    await db.commit()

    try:
        # Step 3: Validate storage provider.
        if storage_provider != "local":
            raise ValueError(
                f"Unsupported storage provider: {storage_provider}"
            )

        # Step 4: Resolve the physical file path safely.
        storage = LocalStorage()
        file_path = storage.resolve_path(storage_key)

        if not file_path.exists() or not file_path.is_file():
            raise FileNotFoundError(
                "Stored document file does not exist"
            )

        # Step 5: Extract, clean, chunk and persist.
        ingestion_result = await ingest_and_store_document(
            db=db,
            file_path=file_path,
            document_id=document_id,
            tenant_id=tenant_id,
        )

        # Step 6: Mark indexed in the same transaction
        # as chunk persistence.
        await transition_document_status(
            db=db,
            tenant_id=tenant_id,
            document_id=document_id,
            expected_status="processing",
            new_status="indexed",
        )

        await db.commit()

        return DocumentProcessingResult(
            document_id=ingestion_result.document_id,
            tenant_id=ingestion_result.tenant_id,
            total_characters=ingestion_result.total_characters,
            total_chunks=ingestion_result.total_chunks,
            stored_chunk_ids=ingestion_result.stored_chunk_ids,
        )

    except Exception as exc:
        # Step 7: Roll back partial chunk persistence.
        await db.rollback()

        try:
            # Step 8: Mark failed in a separate transaction.
            await transition_document_status(
                db=db,
                tenant_id=tenant_id,
                document_id=document_id,
                expected_status="processing",
                new_status="failed",
            )

            await db.commit()

        except Exception as status_error:
            await db.rollback()

            raise DocumentProcessingError(
                "Processing failed and document status "
                "could not be updated to failed"
            ) from status_error

        raise DocumentProcessingError(
            "Document processing failed"
        ) from exc
