
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.outbox_event import OutboxEvent
from app.services.document_management import (
    InvalidDocumentStatusTransition,
    transition_document_status,
)


DOCUMENT_PROCESS_EVENT = "document.process"

QUEUEABLE_DOCUMENT_STATUSES = {"uploaded", "failed"}


async def queue_document_for_processing(
    db: AsyncSession,
    tenant_id: UUID,
    document_id: UUID,
    expected_status: str,
) -> OutboxEvent:
    """
    Atomically queue a document and create its processing event.

    The caller owns the transaction and must commit or roll back.

    This function never commits independently.
    """

    if expected_status not in QUEUEABLE_DOCUMENT_STATUSES:
        raise InvalidDocumentStatusTransition(
            f"Documents with status '{expected_status}' "
            "cannot be queued"
        )

    # Step 1: Atomically transition the document to queued.
    document = await transition_document_status(
        db=db,
        tenant_id=tenant_id,
        document_id=document_id,
        expected_status=expected_status,
        new_status="queued",
    )

    # Step 2: Create the corresponding outbox event.
    event = OutboxEvent(
        tenant_id=tenant_id,
        document_id=document.id,
        event_type=DOCUMENT_PROCESS_EVENT,
        payload={
            "tenant_id": str(tenant_id),
            "document_id": str(document.id),
        },
        status="pending",
    )

    db.add(event)

    # Step 3: Flush both operations without committing.
    await db.flush()

    return event
