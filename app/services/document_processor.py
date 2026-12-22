import asyncio
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import (
    OperationalError,
    TimeoutError as SQLAlchemyTimeoutError,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.models.document import Document

from app.services.document_ingestion import ingest_and_store_document
from app.services.document_extraction import DocumentExtractionError

from app.services.document_management import (
    claim_document_for_processing,
    renew_document_processing_lease,
    transition_document_status_for_worker,
    release_document_for_retry,
    InvalidDocumentStatusTransition,
    DocumentNotFoundError,
)

from app.storage.local_storage import LocalStorage


# ============================================================
# EXCEPTIONS
# ============================================================

class DocumentProcessingError(Exception):
    """Base exception for document processing failures."""


class PermanentDocumentProcessingError(DocumentProcessingError):
    """Raised when retrying cannot resolve the failure."""


class TransientDocumentProcessingError(DocumentProcessingError):
    """Raised when a temporary infrastructure failure occurs."""


# ============================================================
# PROCESSING RESULT
# ============================================================

@dataclass(frozen=True)
class DocumentProcessingResult:
    document_id: UUID
    tenant_id: UUID
    total_characters: int
    total_chunks: int
    stored_chunk_ids: list[UUID]


# ============================================================
# DOCUMENT LEASE HEARTBEAT
# ============================================================

async def maintain_document_lease(
    tenant_id: UUID,
    document_id: UUID,
    worker_id: str,
) -> None:
    """
    Periodically renew the document processing lease.

    Uses an independent database session so heartbeat
    transactions do not interfere with document ingestion.
    """

    while True:
        await asyncio.sleep(
            settings.DOCUMENT_PROCESSING_HEARTBEAT_SECONDS
        )

        async with AsyncSessionLocal() as heartbeat_db:

            renewed = await renew_document_processing_lease(
                db=heartbeat_db,
                tenant_id=tenant_id,
                document_id=document_id,
                worker_id=worker_id,
            )

            if not renewed:
                raise DocumentProcessingError(
                    "Document processing lease was lost"
                )

            await heartbeat_db.commit()


# ============================================================
# INGESTION WITH HEARTBEAT
# ============================================================

async def run_ingestion_with_lease(
    db: AsyncSession,
    file_path: Path,
    tenant_id: UUID,
    document_id: UUID,
    worker_id: str,
    original_filename :str,
):
    """
    Run document ingestion and heartbeat concurrently.

    If heartbeat renewal fails, ingestion is cancelled.
    Both tasks are cleaned up before returning or raising.
    """

    heartbeat_task = asyncio.create_task(
        maintain_document_lease(
            tenant_id=tenant_id,
            document_id=document_id,
            worker_id=worker_id,
        )
    )

    ingestion_task = asyncio.create_task(
        ingest_and_store_document(
            db=db,
            file_path=file_path,
            document_id=document_id,
            tenant_id=tenant_id,
            original_filename=original_filename,
        )
    )

    try:
        await asyncio.wait(
            {heartbeat_task, ingestion_task},
            return_when=asyncio.FIRST_COMPLETED,
        )

        # Lease failure takes priority if both tasks finish
        # at approximately the same time.
        if heartbeat_task.done():
            await heartbeat_task

        return await ingestion_task

    finally:

        # Cancel unfinished tasks.
        for task in (heartbeat_task, ingestion_task):
            if not task.done():
                task.cancel()

        # Wait for task cleanup.
        await asyncio.gather(
            heartbeat_task,
            ingestion_task,
            return_exceptions=True,
        )


# ============================================================
# DOCUMENT PROCESSOR
# ============================================================

async def process_document(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
    worker_id: str,
) -> DocumentProcessingResult:
    """
    Process a queued document.

    Lifecycle:

        queued -> processing -> indexed

    Permanent failure:

        processing -> failed

    Transient failure:

        processing -> queued

    Lease ownership is checked before status transitions.
    """

    # --------------------------------------------------------
    # STEP 1: Retrieve document within tenant boundary
    # --------------------------------------------------------

    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
        )
    )

    document = result.scalar_one_or_none()

    if document is None:
        raise DocumentNotFoundError("Document not found")

    # --------------------------------------------------------
    # STEP 2: Claim document or verify existing ownership
    # --------------------------------------------------------

    if document.status == "queued":

        document = await claim_document_for_processing(
            db=db,
            tenant_id=tenant_id,
            document_id=document_id,
            worker_id=worker_id,
        )

    elif document.status == "processing":

        renewed = await renew_document_processing_lease(
            db=db,
            tenant_id=tenant_id,
            document_id=document_id,
            worker_id=worker_id,
        )

        if not renewed:
            raise DocumentProcessingError(
                "Worker does not own a valid processing lease"
            )

    else:
        raise InvalidDocumentStatusTransition(
            f"Cannot process document in status: {document.status}"
        )

    if document.processing_worker_id != worker_id:
        raise DocumentProcessingError(
            "Worker does not own this document"
        )

    storage_key = document.storage_key
    storage_provider = document.storage_provider
    original_filename =  document.filename

    # Commit processing status before extraction.
    await db.commit()

    # --------------------------------------------------------
    # STEP 3: DOCUMENT PROCESSING
    # --------------------------------------------------------

    try:

        # Validate storage provider.
        if storage_provider != "local":
            raise ValueError(
                f"Unsupported storage provider: {storage_provider}"
            )

        # Resolve physical file path.
        storage = LocalStorage()
        file_path = storage.resolve_path(storage_key)

        if not file_path.exists() or not file_path.is_file():
            raise FileNotFoundError(
                "Stored document file does not exist"
            )

        # Run ingestion with automatic heartbeat.
        ingestion_result = await run_ingestion_with_lease(
            db=db,
            file_path=file_path,
            tenant_id=tenant_id,
            document_id=document_id,
            worker_id=worker_id,
            original_filename=original_filename,
        )

        # ----------------------------------------------------
        # STEP 4: MARK DOCUMENT INDEXED
        # ----------------------------------------------------

        await transition_document_status_for_worker(
            db=db,
            tenant_id=tenant_id,
            document_id=document_id,
            worker_id=worker_id,
            expected_status="processing",
            new_status="indexed",
        )

        # Chunk persistence and indexed status are committed
        # in the same transaction.
        await db.commit()

        return DocumentProcessingResult(
            document_id=ingestion_result.document_id,
            tenant_id=ingestion_result.tenant_id,
            total_characters=ingestion_result.total_characters,
            total_chunks=ingestion_result.total_chunks,
            stored_chunk_ids=ingestion_result.stored_chunk_ids,
        )

    # ========================================================
    # STEP 5: TRANSIENT DATABASE / INFRASTRUCTURE FAILURE
    # ========================================================

    except (
        OperationalError,
        SQLAlchemyTimeoutError,
    ) as exc:

        await db.rollback()

        try:

            await release_document_for_retry(
                db=db,
                tenant_id=tenant_id,
                document_id=document_id,
                worker_id=worker_id,
            )

            await db.commit()

        except Exception as release_error:

            await db.rollback()

            raise TransientDocumentProcessingError(
                "Transient failure occurred, but retry release "
                "failed. Lease recovery will handle it."
            ) from release_error

        raise TransientDocumentProcessingError(
            "Temporary infrastructure failure. "
            "Document released for retry."
        ) from exc

    # ========================================================
    # STEP 6: PERMANENT DOCUMENT FAILURE
    # ========================================================

    except (
        ValueError,
        FileNotFoundError,
        DocumentExtractionError,
    ) as exc:

        await db.rollback()

        try:

            await transition_document_status_for_worker(
                db=db,
                tenant_id=tenant_id,
                document_id=document_id,
                worker_id=worker_id,
                expected_status="processing",
                new_status="failed",
            )

            await db.commit()

        except Exception as status_error:

            await db.rollback()

            raise PermanentDocumentProcessingError(
                "Permanent failure occurred, but document "
                "status could not be updated."
            ) from status_error

        raise PermanentDocumentProcessingError(
            "Document processing failed permanently."
        ) from exc

    # ========================================================
    # STEP 7: UNKNOWN FAILURE
    # ========================================================

    except Exception as exc:

        await db.rollback()

        try:

            await release_document_for_retry(
                db=db,
                tenant_id=tenant_id,
                document_id=document_id,
                worker_id=worker_id,
            )

            await db.commit()

        except Exception as release_error:

            await db.rollback()

            raise TransientDocumentProcessingError(
                "Unexpected failure occurred and retry release "
                "failed. Lease recovery will handle it."
            ) from release_error

        raise TransientDocumentProcessingError(
            "Unexpected processing failure. "
            "Document released for bounded retry."
        ) from exc