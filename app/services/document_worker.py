import asyncio
import json
import logging
import socket
from dataclasses import dataclass
from uuid import UUID, uuid4

from redis.exceptions import ResponseError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.db.redis import redis_client
from app.db.session import AsyncSessionLocal
from app.models.document import Document
from app.models.outbox_event import OutboxEvent
from app.services.document_management import reclaim_expired_document
from app.services.document_processor import process_document
from app.services.worker_retry import (
    FailureType,
    classify_processing_error,
    dispatch_due_retries,
    get_next_retry_count,
    move_message_to_dlq,
    schedule_document_retry,
    should_move_to_dlq,
)


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------
# Worker identity
# ---------------------------------------------------------------------

def generate_worker_id() -> str:
    """Generate a unique Redis consumer identity."""

    hostname = socket.gethostname()
    unique_id = uuid4().hex[:12]

    return f"document-worker-{hostname}-{unique_id}"


# ---------------------------------------------------------------------
# Message schema
# ---------------------------------------------------------------------

@dataclass(frozen=True)
class DocumentProcessingMessage:
    event_id: UUID
    event_type: str
    tenant_id: UUID
    document_id: UUID
    payload: dict


# ---------------------------------------------------------------------
# Message validation
# ---------------------------------------------------------------------

def parse_document_message(
    message_data: dict,
) -> DocumentProcessingMessage:
    """Validate and parse a Redis document-processing message."""

    if not isinstance(message_data, dict):
        raise ValueError("Redis message must be a dictionary")

    required_fields = {
        "event_id",
        "event_type",
        "tenant_id",
        "document_id",
        "payload",
    }

    missing_fields = required_fields - set(message_data)

    if missing_fields:
        raise ValueError(
            f"Missing Redis message fields: {sorted(missing_fields)}"
        )

    try:
        event_id = UUID(message_data["event_id"])
        tenant_id = UUID(message_data["tenant_id"])
        document_id = UUID(message_data["document_id"])

    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid UUID in Redis message") from exc

    event_type = message_data["event_type"]

    if not isinstance(event_type, str):
        raise ValueError("Event type must be a string")

    if event_type != "document.process":
        raise ValueError(f"Unsupported event type: {event_type}")

    raw_payload = message_data["payload"]

    try:
        if isinstance(raw_payload, str):
            payload = json.loads(raw_payload)

        elif isinstance(raw_payload, dict):
            payload = raw_payload

        else:
            raise ValueError("Payload must be JSON or a dictionary")

    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError("Invalid JSON event payload") from exc

    if not isinstance(payload, dict):
        raise ValueError("Event payload must be a JSON object")

    required_payload_fields = {
        "tenant_id",
        "document_id",
    }

    missing_payload_fields = required_payload_fields - set(payload)

    if missing_payload_fields:
        raise ValueError(
            f"Missing payload fields: {sorted(missing_payload_fields)}"
        )

    try:
        payload_tenant_id = UUID(payload["tenant_id"])
        payload_document_id = UUID(payload["document_id"])

    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid UUID in event payload") from exc

    if payload_tenant_id != tenant_id:
        raise ValueError("Tenant ID mismatch in event payload")

    if payload_document_id != document_id:
        raise ValueError("Document ID mismatch in event payload")

    return DocumentProcessingMessage(
        event_id=event_id,
        event_type=event_type,
        tenant_id=tenant_id,
        document_id=document_id,
        payload=payload,
    )


# ---------------------------------------------------------------------
# Document processing
# ---------------------------------------------------------------------

async def process_document_message(
    message_data: dict,
    worker_id: str | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> bool:
    """
    Validate and process a document-processing event.

    Returns True when the event has been handled successfully.
    """

    worker_id = worker_id or generate_worker_id()
    session_factory = session_factory or AsyncSessionLocal

    message = parse_document_message(message_data)

    async with session_factory() as db:

        # Tenant-scoped outbox event lookup.
        event_result = await db.execute(
            select(OutboxEvent).where(
                OutboxEvent.id == message.event_id,
                OutboxEvent.tenant_id == message.tenant_id,
            )
        )

        event = event_result.scalar_one_or_none()

        if event is None:
            raise ValueError("Outbox event does not exist")

        if event.tenant_id != message.tenant_id:
            raise ValueError("Document does not exist")

        if event.document_id != message.document_id:
            raise ValueError("Outbox event document mismatch")

        if event.event_type != message.event_type:
            raise ValueError("Outbox event type mismatch")

        # Tenant-scoped document lookup.
        document_result = await db.execute(
            select(Document).where(
                Document.id == message.document_id,
                Document.tenant_id == message.tenant_id,
            )
        )

        document = document_result.scalar_one_or_none()

        if document is None:
            raise ValueError("Document does not exist")

        # Idempotency: completed documents need no further processing.
        if document.status in {"indexed", "archived"}:
            return True

        if document.status == "queued":

            await process_document(
                db=db,
                tenant_id=message.tenant_id,
                document_id=message.document_id,
                worker_id=worker_id,
            )

            return True

        if document.status == "processing":

            await reclaim_expired_document(
                db=db,
                tenant_id=message.tenant_id,
                document_id=message.document_id,
                new_worker_id=worker_id,
            )

            await db.commit()

            await process_document(
                db=db,
                tenant_id=message.tenant_id,
                document_id=message.document_id,
                worker_id=worker_id,
            )

            return True

        raise ValueError(
            f"Document cannot be processed from status: {document.status}"
        )


# ---------------------------------------------------------------------
# Redis consumer group
# ---------------------------------------------------------------------

async def ensure_document_consumer_group() -> None:
    """Create the Redis consumer group if it does not already exist."""

    try:
        await redis_client.xgroup_create(
            name=settings.OUTBOX_REDIS_STREAM,
            groupname=settings.OUTBOX_REDIS_CONSUMER_GROUP,
            id="0",
            mkstream=True,
        )

        logger.info(
            "Redis consumer group created: %s",
            settings.OUTBOX_REDIS_CONSUMER_GROUP,
        )

    except ResponseError as exc:

        if "BUSYGROUP" in str(exc):

            logger.info(
                "Redis consumer group already exists: %s",
                settings.OUTBOX_REDIS_CONSUMER_GROUP,
            )

        else:
            raise


# ---------------------------------------------------------------------
# Read new messages
# ---------------------------------------------------------------------

async def read_document_messages(
    consumer_name: str | None = None,
    count: int | None = None,
    block_ms: int | None = None,
):
    """Read new document-processing messages from the consumer group."""

    consumer_name = consumer_name or settings.OUTBOX_CONSUMER_NAME
    count = count or settings.OUTBOX_CONSUMER_BATCH_SIZE

    block_ms = (
        block_ms
        if block_ms is not None
        else settings.OUTBOX_CONSUMER_BLOCK_MS
    )

    return await redis_client.xreadgroup(
        groupname=settings.OUTBOX_REDIS_CONSUMER_GROUP,
        consumername=consumer_name,
        streams={
            settings.OUTBOX_REDIS_STREAM: ">"
        },
        count=count,
        block=block_ms,
    )


# ---------------------------------------------------------------------
# Acknowledge messages
# ---------------------------------------------------------------------

async def acknowledge_document_message(message_id: str) -> int:
    """Acknowledge a successfully processed Redis message."""

    return await redis_client.xack(
        settings.OUTBOX_REDIS_STREAM,
        settings.OUTBOX_REDIS_CONSUMER_GROUP,
        message_id,
    )


# ---------------------------------------------------------------------
# Pending message recovery
# ---------------------------------------------------------------------

async def claim_pending_document_messages(
    consumer_name: str | None = None,
    min_idle_ms: int | None = None,
    count: int | None = None,
    start_id: str = "0-0",
):
    """Claim abandoned pending messages from another consumer."""

    consumer_name = consumer_name or settings.OUTBOX_CONSUMER_NAME

    min_idle_ms = (
        min_idle_ms
        if min_idle_ms is not None
        else settings.OUTBOX_CONSUMER_CLAIM_IDLE_MS
    )

    count = count or settings.OUTBOX_CONSUMER_BATCH_SIZE

    return await redis_client.xautoclaim(
        name=settings.OUTBOX_REDIS_STREAM,
        groupname=settings.OUTBOX_REDIS_CONSUMER_GROUP,
        consumername=consumer_name,
        min_idle_time=min_idle_ms,
        start_id=start_id,
        count=count,
    )


# ---------------------------------------------------------------------
# Retry and dead-letter queue handling
# ---------------------------------------------------------------------

async def handle_document_message_failure(
    message_id: str,
    message_data: dict,
    error: Exception,
) -> None:
    """
    Route a failed message to delayed retry or the DLQ.

    Retry/DLQ helpers atomically acknowledge the original stream
    message as part of their Redis Lua operation.
    """

    failure_type = classify_processing_error(error)
    retry_count = get_next_retry_count(message_data)

    if (
        failure_type == FailureType.PERMANENT
        or should_move_to_dlq(retry_count, failure_type)
    ):

        await move_message_to_dlq(
            message_id=message_id,
            message_data=message_data,
            failure_reason=str(error),
            delivery_count=retry_count,
        )

        logger.error(
            "Message moved to DLQ: message_id=%s attempt=%s reason=%s",
            message_id,
            retry_count,
            error,
        )

        return

    delay = await schedule_document_retry(
        message_id=message_id,
        message_data=message_data,
        delivery_count=retry_count,
    )

    logger.warning(
        "Message scheduled for retry: message_id=%s attempt=%s "
        "delay=%s reason=%s",
        message_id,
        retry_count,
        delay,
        error,
    )


# ---------------------------------------------------------------------
# Process individual stream message
# ---------------------------------------------------------------------

async def _process_stream_message(
    message_id: str,
    message_data: dict,
    worker_id: str,
) -> None:
    """Process one stream message and route failures safely."""

    try:

        handled = await process_document_message(
            message_data=message_data,
            worker_id=worker_id,
        )

        if handled:
            await acknowledge_document_message(message_id)

    except asyncio.CancelledError:
        raise

    except Exception as exc:

        # If retry/DLQ handling itself fails, leave the original
        # message pending so XAUTOCLAIM can recover it later.
        await handle_document_message_failure(
            message_id=message_id,
            message_data=message_data,
            error=exc,
        )


# ---------------------------------------------------------------------
# Main document consumer
# ---------------------------------------------------------------------

async def consume_document_messages(
    worker_id: str | None = None,
    stop_event: asyncio.Event | None = None,
) -> None:
    """
    Continuously consume Redis document events.

    Graceful shutdown:
      - Stop accepting new messages when stop_event is set.
      - Finish the currently executing message.
      - Leave unprocessed messages pending for recovery.
      - Do not acknowledge messages that were not processed.
    """

    # Generate a unique consumer identity for each worker process.
    worker_id = worker_id or generate_worker_id()

    stop_event = stop_event or asyncio.Event()

    await ensure_document_consumer_group()

    logger.info(
        "Document worker started: worker_id=%s",
        worker_id,
    )

    pending_start_id = "0-0"

    while not stop_event.is_set():

        try:

            # Publish due retries.
            await dispatch_due_retries(
                batch_size=settings.OUTBOX_CONSUMER_BATCH_SIZE,
            )

            if stop_event.is_set():
                break

            # Recover abandoned pending messages.
            pending_result = await claim_pending_document_messages(
                consumer_name=worker_id,
                start_id=pending_start_id,
            )

            pending_start_id = pending_result[0]
            pending_messages = pending_result[1]

            for message_id, message_data in pending_messages:

                if stop_event.is_set():
                    break

                # Finish the current message before checking shutdown again.
                await _process_stream_message(
                    message_id=message_id,
                    message_data=message_data,
                    worker_id=worker_id,
                )

            if stop_event.is_set():
                break

            # Finish scanning pending messages before reading new messages.
            if pending_start_id != "0-0":
                continue

            # Read new messages.
            messages = await read_document_messages(
                consumer_name=worker_id,
            )

            if stop_event.is_set():
                break

            if not messages:
                continue

            for _, stream_messages in messages:

                for message_id, message_data in stream_messages:

                    if stop_event.is_set():
                        break

                    await _process_stream_message(
                        message_id=message_id,
                        message_data=message_data,
                        worker_id=worker_id,
                    )

                if stop_event.is_set():
                    break

        except asyncio.CancelledError:

            logger.info(
                "Document worker cancelled: worker_id=%s",
                worker_id,
            )

            raise

        except Exception:

            logger.exception(
                "Document worker error: worker_id=%s",
                worker_id,
            )

            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=5,
                )

            except asyncio.TimeoutError:
                pass

    logger.info(
        "Document worker stopped gracefully: worker_id=%s",
        worker_id,
    )