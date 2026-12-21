import asyncio
import uuid

import pytest
from sqlalchemy import select
from datetime import datetime,timedelta,timezone
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.models.tenant import Tenant
from app.models.user import User
from app.models.document import Document
from app.models.outbox_event import OutboxEvent
from app.core.config import settings
from app.services.outbox_publisher import (
    claim_outbox_events,
    mark_event_published,
    mark_event_failed
)

async def create_pending_event(session_factory):
    """Create an isolated tenant, document, and pending outbox event."""

    async with session_factory() as db:
        tenant = Tenant(
            name="Publisher Test Tenant",
            slug=f"publisher-test-{uuid.uuid4().hex[:8]}",
        )
        db.add(tenant)
        await db.flush()

        user = User(
            tenant_id=tenant.id,
            email=f"{uuid.uuid4().hex[:8]}@example.com",
            full_name="Publisher Test User",
            hashed_password="test-hash",
            is_active=True,
        )
        db.add(user)
        await db.flush()

        document = Document(
            tenant_id=tenant.id,
            uploaded_by=user.id,
            filename="publisher-test.txt",
            storage_key=f"{tenant.id}/{uuid.uuid4()}.txt",
            storage_provider="local",
            content_type="text/plain",
            file_size=100,
            checksum="a" * 64,
            status="queued",
            document_metadata={},
        )
        db.add(document)
        await db.flush()

        event = OutboxEvent(
            tenant_id=tenant.id,
            document_id=document.id,
            event_type="document.process",
            payload={
                "tenant_id": str(tenant.id),
                "document_id": str(document.id),
            },
            status="pending",
        )

        db.add(event)
        await db.commit()

        return event.id


@pytest.mark.asyncio
async def test_claim_pending_outbox_event(db_engine):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        claimed_events = await claim_outbox_events(
            db,
            publisher_id="test-publisher-01",
            batch_size=1,
        )

        await db.commit()

    assert len(claimed_events) == 1
    assert claimed_events[0].id == event_id
    assert claimed_events[0].status == "processing"
    assert claimed_events[0].locked_by == "test-publisher-01"
    assert claimed_events[0].attempts == 1


@pytest.mark.asyncio
async def test_two_publishers_do_not_claim_same_event(db_engine):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async def claim(publisher_id):
        async with session_factory() as db:
            events = await claim_outbox_events(
                db,
                publisher_id=publisher_id,
                batch_size=1,
            )

            await db.commit()
            return events

    results = await asyncio.gather(
        claim("publisher-A"),
        claim("publisher-B"),
    )

    claimed_ids = [
        event.id
        for events in results
        for event in events
    ]

    # The same event must never be claimed twice.
    assert claimed_ids.count(event_id) == 1

    # Exactly one publisher should claim this event.
    assert sum(len(events) for events in results) == 1

    # Verify persisted database state.
    async with session_factory() as db:
        result = await db.execute(
            select(OutboxEvent).where(
                OutboxEvent.id == event_id
            )
        )

        persisted_event = result.scalar_one()

        assert persisted_event.status == "processing"
        assert persisted_event.attempts == 1
        assert persisted_event.locked_by in {
            "publisher-A",
            "publisher-B",
        }
@pytest.mark.asyncio
async def test_mark_event_published(db_engine):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        events = await claim_outbox_events(
            db,
            publisher_id="publisher-A",
            batch_size=1,
        )
        await db.commit()

    async with session_factory() as db:
        success = await mark_event_published(
            db,
            event_id=event_id,
            publisher_id="publisher-A",
        )
        await db.commit()

    assert success is True

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        assert event.status == "published"
        assert event.published_at is not None
        assert event.locked_by is None
        assert event.locked_at is None


@pytest.mark.asyncio
async def test_mark_event_failed_schedules_retry(db_engine):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        await claim_outbox_events(
            db,
            publisher_id="publisher-A",
            batch_size=1,
        )
        await db.commit()

    before_failure = datetime.now(timezone.utc)

    async with session_factory() as db:
        success = await mark_event_failed(
            db,
            event_id=event_id,
            publisher_id="publisher-A",
            error_message="Redis connection failed",
        )
        await db.commit()

    assert success is True

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        expected_delay = settings.OUTBOX_RETRY_BASE_SECONDS

        assert event.status == "pending"
        assert event.available_at >= (
            before_failure + timedelta(seconds=expected_delay)
        )
        assert event.last_error == "Redis connection failed"
        assert event.locked_by is None
        assert event.locked_at is None
@pytest.mark.asyncio
async def test_maximum_attempts_marks_event_failed(db_engine):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        await claim_outbox_events(
            db,
            publisher_id="publisher-A",
            batch_size=1,
        )

        event = await db.get(OutboxEvent, event_id)
        event.attempts = settings.OUTBOX_MAX_ATTEMPTS

        await db.commit()

    async with session_factory() as db:
        success = await mark_event_failed(
            db,
            event_id=event_id,
            publisher_id="publisher-A",
            error_message="Maximum retry test",
        )
        await db.commit()

    assert success is True

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        assert event.status == "failed"
        assert event.last_error == "Maximum retry test"
        assert event.locked_by is None
        assert event.locked_at is None

@pytest.mark.asyncio
async def test_stale_publisher_cannot_mark_event_published(db_engine):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    # Publisher A claims the event.
    async with session_factory() as db:
        await claim_outbox_events(
            db,
            publisher_id="publisher-A",
            batch_size=1,
        )
        await db.commit()

    # Simulate Publisher A's lease expiring.
    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        event.locked_at = datetime.now(timezone.utc) - timedelta(
            seconds=settings.OUTBOX_LEASE_SECONDS + 10
        )

        await db.commit()

    # Publisher B reclaims the expired event.
    async with session_factory() as db:
        events = await claim_outbox_events(
            db,
            publisher_id="publisher-B",
            batch_size=1,
        )
        await db.commit()

        assert len(events) == 1

    # Publisher A must no longer be able to publish it.
    async with session_factory() as db:
        success = await mark_event_published(
            db,
            event_id=event_id,
            publisher_id="publisher-A",
        )
        await db.commit()

    assert success is False

    # Publisher B still owns the event.
    async with session_factory() as db:
        success = await mark_event_published(
            db,
            event_id=event_id,
            publisher_id="publisher-B",
        )
        await db.commit()

    assert success is True