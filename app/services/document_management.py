
from typing import AsyncIterable
from uuid import UUID
from sqlalchemy import select,update,func ,text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.models.document import Document
from app.storage.local_storage import LocalStorage


class DocumentManagementError(Exception):
    """Raised when document persistence fails."""

DOCUMENT_STATUS_TRANSITIONS = {
    "uploaded": {"queued"},
    "queued": {"processing"},
    "processing": {"indexed", "failed","queued"},
    "indexed": {"archived"},
    "failed": {"queued", "archived"},
    "archived": set(),
}


class InvalidDocumentStatusTransition(DocumentManagementError):
    """Raised when a document status transition is invalid."""


class DocumentNotFoundError(DocumentManagementError):
    """Raised when a tenant-scoped document does not exist."""


async def transition_document_status(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
    expected_status: str,
    new_status: str,
) -> Document:
    """
    Atomically transition a document to its next lifecycle state.

    The caller owns the transaction and must commit.
    """

    allowed_transitions = DOCUMENT_STATUS_TRANSITIONS.get(
        expected_status
    )

    if allowed_transitions is None:
        raise InvalidDocumentStatusTransition(
            f"Unknown document status: {expected_status}"
        )

    if new_status not in allowed_transitions:
        raise InvalidDocumentStatusTransition(
            f"Transition from {expected_status} "
            f"to {new_status} is not allowed"
        )

    statement = (
        update(Document)
        .where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
            Document.status == expected_status,
        )
        .values(
            status=new_status,
            updated_at=func.now(),
        )
        .returning(Document)
    )

    result = await db.execute(statement)
    document = result.scalar_one_or_none()

    if document is not None:
        return document

    # Distinguish missing documents from stale/concurrent transitions.
    lookup = await db.execute(
        select(Document.id, Document.status).where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
        )
    )

    existing = lookup.one_or_none()

    if existing is None:
        raise DocumentNotFoundError(
            "Document not found"
        )

    raise InvalidDocumentStatusTransition(
        f"Document is currently {existing.status}, "
        f"expected {expected_status}"
    )

async def claim_document_for_processing(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
    worker_id: str,
) -> Document:
    """
    Atomically claim a queued document for processing.
    """

    if not worker_id or len(worker_id) > 100:
        raise ValueError("Invalid worker_id")

    statement = (
        update(Document)
        .where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
            Document.status == "queued",
        )
        .values(
        status="processing",
        processing_worker_id=worker_id,
        processing_started_at=func.now(),
        processing_heartbeat_at=func.now(),
        updated_at=func.now(),
)
        .returning(Document)
    )

    result = await db.execute(statement)
    document = result.scalar_one_or_none()

    if document is not None:
        return document

    lookup = await db.execute(
        select(Document.id, Document.status).where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
        )
    )

    existing = lookup.one_or_none()

    if existing is None:
        raise DocumentNotFoundError("Document not found")

    raise InvalidDocumentStatusTransition(
        f"Document is currently {existing.status}; "
        "expected queued"
)
async def renew_document_processing_lease(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
    worker_id: str,
) -> bool:
    """Renew the lease owned by the specified worker."""

    if not worker_id or len(worker_id) > 100:
        raise ValueError("Invalid worker_id")

    statement = (
        update(Document)
        .where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
            Document.status == "processing",
            Document.processing_worker_id == worker_id,
            Document.processing_heartbeat_at.is_not(None),
            Document.processing_heartbeat_at > func.now()- text(f"INTERVAL '{settings.DOCUMENT_PROCESSING_LEASE_SECONDS} seconds'"
),
        )
        .values(
            processing_heartbeat_at=func.now(),
            updated_at=func.now(),
        )
        .returning(Document.id)
    )

    result = await db.execute(statement)
    return result.scalar_one_or_none() is not None
async def reclaim_expired_document(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
    new_worker_id: str,
) -> Document:
    """
    Atomically reclaim a document whose processing lease expired.

    The caller owns the transaction.
    """

    if not new_worker_id or len(new_worker_id) > 100:
        raise ValueError("Invalid worker_id")

    statement = (
        update(Document)
        .where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
            Document.status == "processing",
            Document.processing_heartbeat_at.is_not(None),
            Document.processing_heartbeat_at <= func.now()- text(
            f"INTERVAL '{settings.DOCUMENT_PROCESSING_LEASE_SECONDS} seconds'"
),
        )
        .values(
        processing_worker_id=new_worker_id,
        processing_heartbeat_at=func.now(),
        updated_at=func.now(),
)
        .returning(Document)
    )

    result = await db.execute(statement)
    document = result.scalar_one_or_none()

    if document is not None:
        return document

    lookup = await db.execute(
        select(Document.id, Document.status).where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
        )
    )

    existing = lookup.one_or_none()

    if existing is None:
        raise DocumentNotFoundError("Document not found")

    raise InvalidDocumentStatusTransition(
        "Document is not eligible for lease recovery")

async def transition_document_status_for_worker(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
    worker_id: str,
    expected_status: str,
    new_status: str,
) -> Document:
    """
    Atomically transition document status only if the worker
    owns a valid, unexpired processing lease.

    The caller owns the transaction.
    """

    if not worker_id or len(worker_id) > 100:
        raise ValueError("Invalid worker_id")

    allowed_transitions = DOCUMENT_STATUS_TRANSITIONS.get(
        expected_status
    )

    if allowed_transitions is None or new_status not in allowed_transitions:
        raise InvalidDocumentStatusTransition(
            f"Transition from {expected_status} "
            f"to {new_status} is not allowed"
        )

    statement = (
        update(Document)
        .where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
            Document.status == expected_status,
            Document.processing_worker_id == worker_id,
            Document.processing_heartbeat_at.is_not(None),
            Document.processing_heartbeat_at
            > func.now()
            - text(
                f"INTERVAL '{settings.DOCUMENT_PROCESSING_LEASE_SECONDS} seconds'"
            ),
        )
        .values(
            status=new_status,
            updated_at=func.now(),
        )
        .returning(Document)
    )

    result = await db.execute(statement)
    document = result.scalar_one_or_none()

    if document is None:
        raise InvalidDocumentStatusTransition(
            "Worker does not own a valid processing lease"
        )

    return document
async def release_document_for_retry(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
    worker_id: str,
) -> Document:
    """
    Return a document to queued status after a transient failure.

    Only the worker holding a valid processing lease
    can release the document.
    """

    if not worker_id or len(worker_id) > 100:
        raise ValueError("Invalid worker_id")

    statement = (
        update(Document)
        .where(
            Document.id == document_id,
            Document.tenant_id == tenant_id,
            Document.status == "processing",
            Document.processing_worker_id == worker_id,
            Document.processing_heartbeat_at.is_not(None),
            Document.processing_heartbeat_at
            > func.now()
            - text(
                f"INTERVAL '{settings.DOCUMENT_PROCESSING_LEASE_SECONDS} seconds'"
            ),
        )
        .values(
            status="queued",
            processing_worker_id=None,
            processing_started_at=None,
            processing_heartbeat_at=None,
            updated_at=func.now(),
        )
        .returning(Document)
    )

    result = await db.execute(statement)
    document = result.scalar_one_or_none()

    if document is None:
        raise InvalidDocumentStatusTransition(
            "Cannot release document: worker does not own a valid lease"
        )

    return document
async def upload_document(
    db: AsyncSession,
    tenant_id: UUID,
    uploaded_by: UUID,
    filename: str,
    content_type: str,
    chunks: AsyncIterable[bytes],
) -> Document:

    if not filename or not filename.strip():
        raise ValueError("Filename cannot be empty")

    if len(filename) > 255:
        raise ValueError("Filename cannot exceed 255 characters")

    if not content_type:
        raise ValueError("Content type is required")

    storage = LocalStorage()

    # Step 1: Save physical file.
    stored_file = await storage.save_stream(
        tenant_id=tenant_id,
        chunks=chunks,
    )

    try:
        # Step 2: Create database metadata.
        document = Document(
            tenant_id=tenant_id,
            uploaded_by=uploaded_by,
            filename=filename,
            storage_key=stored_file.storage_key,
            storage_provider="local",
            content_type=content_type,
            file_size=stored_file.file_size,
            checksum=stored_file.checksum,
            status="uploaded",
        )

        db.add(document)

        # Step 3: Send INSERT to PostgreSQL.
        await db.flush()

        return document

    except Exception as exc:
        await db.rollback()

        try:
            # Remove physical file if DB persistence fails.
            await storage.delete(stored_file.storage_key)
        except Exception as cleanup_error:
            raise DocumentManagementError(
                "Database persistence failed and file cleanup "
                "also failed. Manual cleanup may be required."
            ) from cleanup_error

        raise DocumentManagementError(
            "Unable to save document metadata"
        ) from exc

async def list_documents(
    db: AsyncSession,
    tenant_id: UUID,
    skip: int = 0,
    limit: int = 20,
) -> list[Document]:
    """Return documents belonging only to the specified tenant."""

    if skip < 0:
        raise ValueError("skip cannot be negative")

    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")

    statement = (
        select(Document)
        .where(Document.tenant_id == tenant_id)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .offset(skip)
        .limit(limit)
    )

    result = await db.execute(statement)
    return list(result.scalars().all())


async def get_document(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
) -> Document | None:
    """Retrieve a document belonging only to the specified tenant."""

    statement = select(Document).where(
        Document.id == document_id,
        Document.tenant_id == tenant_id,
    )

    result = await db.execute(statement)
    return result.scalar_one_or_none()