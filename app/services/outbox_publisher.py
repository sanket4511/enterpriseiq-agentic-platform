import logging

from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.outbox_event import OutboxEvent
from app.core.config import settings
from app.db.redis import redis_client


logger = logging.getLogger(__name__)
async def mark_exhausted_events_failed(
    db: AsyncSession,
) -> int:
    """Mark events that have exhausted their retry attempts as failed."""

    now = datetime.now(timezone.utc)

    lease_expiry = now - timedelta(
        seconds=settings.OUTBOX_LEASE_SECONDS
    )

    exhausted_processing = and_(
        OutboxEvent.status == "processing",
        or_(
            OutboxEvent.locked_at.is_(None),
            OutboxEvent.locked_at < lease_expiry,
        ),
    )

    eligible_for_failure = or_(
        OutboxEvent.status == "pending",
        exhausted_processing,
    )

    statement = (
        update(OutboxEvent)
        .where(
            eligible_for_failure,
            OutboxEvent.attempts >= settings.OUTBOX_MAX_ATTEMPTS,
        )
        .values(
            status="failed",
            locked_at=None,
            locked_by=None,
            last_error="Maximum retry attempts exceeded",
        )
    )

    result = await db.execute(statement)
    return result.rowcount or 0


async def claim_outbox_events(
    db: AsyncSession,
    *,
    publisher_id: str,
    batch_size: int | None = None,
) -> list[OutboxEvent]:
    """Atomically claim eligible outbox events."""

    if not publisher_id or not publisher_id.strip():
        raise ValueError("Publisher ID must not be empty")

    effective_batch_size = (
        settings.OUTBOX_BATCH_SIZE
        if batch_size is None
        else batch_size
    )

    if effective_batch_size < 1:
        raise ValueError("Batch size must be positive")

    now = datetime.now(timezone.utc)

    lease_expiry = now - timedelta(
        seconds=settings.OUTBOX_LEASE_SECONDS
    )

    await mark_exhausted_events_failed(db)

    eligible_events = or_(
        and_(
            OutboxEvent.status == "pending",
            OutboxEvent.available_at <= now,
        ),
        and_(
            OutboxEvent.status == "processing",
            or_(
                OutboxEvent.locked_at.is_(None),
                OutboxEvent.locked_at < lease_expiry,
            ),
        ),
    )

    query = (
        select(OutboxEvent)
        .where(
            eligible_events,
            OutboxEvent.attempts < settings.OUTBOX_MAX_ATTEMPTS,
        )
        .order_by(
            OutboxEvent.available_at,
            OutboxEvent.created_at,
            OutboxEvent.id,
        )
        .limit(effective_batch_size)
        .with_for_update(skip_locked=True)
    )

    result = await db.execute(query)
    events = list(result.scalars().all())

    for event in events:
        event.status = "processing"
        event.locked_at = now
        event.locked_by = publisher_id
        event.attempts += 1

    await db.flush()

    return events


async def mark_event_published(
    db: AsyncSession,
    *,
    event_id,
    publisher_id: str,
) -> bool:
    """Mark an event published only if this publisher owns its lease."""

    now = datetime.now(timezone.utc)

    statement = (
        update(OutboxEvent)
        .where(
            OutboxEvent.id == event_id,
            OutboxEvent.status == "processing",
            OutboxEvent.locked_by == publisher_id,
        )
        .values(
            status="published",
            published_at=now,
            locked_at=None,
            locked_by=None,
            last_error=None,
        )
    )

    result = await db.execute(statement)
    await db.flush()

    return result.rowcount == 1


async def mark_event_failed(
    db: AsyncSession,
    *,
    event_id,
    publisher_id: str,
    error_message: str,
) -> bool:
    """Release the lease and schedule retry using exponential backoff."""

    result = await db.execute(
        select(OutboxEvent)
        .where(
            OutboxEvent.id == event_id,
            OutboxEvent.status == "processing",
            OutboxEvent.locked_by == publisher_id,
        )
        .with_for_update()
    )

    event = result.scalar_one_or_none()

    if event is None:
        return False

    now = datetime.now(timezone.utc)

    if event.attempts >= settings.OUTBOX_MAX_ATTEMPTS:
        event.status = "failed"
    else:
        retry_delay = min(
            settings.OUTBOX_RETRY_BASE_SECONDS
            * (2 ** (event.attempts - 1)),
            settings.OUTBOX_RETRY_MAX_SECONDS,
        )

        event.status = "pending"
        event.available_at = now + timedelta(seconds=retry_delay)

    event.last_error = error_message[:2000]
    event.locked_at = None
    event.locked_by = None

    await db.flush()

    return True
async def publish_outbox_events(
    session_factory,
    *,
    publisher_id: str,
    batch_size: int | None = None,
) -> dict[str, int]:
    """
    Publish claimed PostgreSQL outbox events to Redis Streams.

    PostgreSQL transactions are kept separate from Redis network calls.
    """

    # Phase 1: Claim events and commit the lease.
    async with session_factory() as db:
        events = await claim_outbox_events(
            db,
            publisher_id=publisher_id,
            batch_size=batch_size,
        )

        await db.commit()

    published = 0
    failed = 0

    # Phase 2: Publish each event outside the claim transaction.
    for event in events:
        try:
            await redis_client.xadd(
                settings.OUTBOX_REDIS_STREAM,
                {
                    "event_id": str(event.id),
                    "event_type": event.event_type,
                    "tenant_id": str(event.tenant_id),
                    "document_id": str(event.document_id),
                    "payload": __import__("json").dumps(event.payload),
                },
            )

        except Exception as exc:
            logger.exception(
                "Failed to publish outbox event to Redis: event_id=%s publisher_id=%s",
                event.id,
                publisher_id,
            )
            async with session_factory() as db:
                handled = await mark_event_failed(
                    db,
                    event_id=event.id,
                    publisher_id=publisher_id,
                    error_message=str(exc),
                )
                await db.commit()

            if handled:
                failed += 1

            continue

                # Phase 3: Mark successful publication.
        async with session_factory() as db:
            handled = await mark_event_published(
                db,
                event_id=event.id,
                publisher_id=publisher_id,
            )
            await db.commit()

        if handled:
            published += 1

    if events:
        logger.info(
            "Outbox publishing completed: claimed=%d published=%d failed=%d",
            len(events),
            published,
            failed,
        )

    # Phase 4: Return publication statistics.
    return {
        "claimed": len(events),
        "published": published,
        "failed": failed,
    }