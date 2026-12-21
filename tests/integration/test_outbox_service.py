import uuid
import asyncio
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy import func
from app.models.tenant import Tenant
from app.models.user import User
from app.models.document import Document
from app.models.outbox_event import OutboxEvent

from app.services.outbox_service import (
    DOCUMENT_PROCESS_EVENT,
    queue_document_for_processing,
)


@pytest.mark.asyncio
async def test_queue_document_creates_outbox_event(db_session):
    # Arrange: create tenant
    tenant = Tenant(
        name="Outbox Test Tenant",
        slug=f"outbox-test-{uuid.uuid4().hex[:8]}",
    )
    db_session.add(tenant)
    await db_session.flush()

    # Arrange: create user
    user = User(
        tenant_id=tenant.id,
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        full_name="Outbox Test User",
        hashed_password="test-hash",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    # Arrange: create document
    document = Document(
        tenant_id=tenant.id,
        uploaded_by=user.id,
        filename="outbox-test.txt",
        storage_key=f"{tenant.id}/{uuid.uuid4()}.txt",
        storage_provider="local",
        content_type="text/plain",
        file_size=100,
        checksum="a" * 64,
        status="uploaded",
        document_metadata={},
    )
    db_session.add(document)
    await db_session.flush()

    # Act: queue document
    event = await queue_document_for_processing(
        db=db_session,
        tenant_id=tenant.id,
        document_id=document.id,
        expected_status="uploaded",
    )

    await db_session.flush()

    # Assert: document status
    await db_session.refresh(document)
    assert document.status == "queued"

    # Assert: outbox event
    assert event.status == "pending"
    assert event.event_type == DOCUMENT_PROCESS_EVENT
    assert event.tenant_id == tenant.id
    assert event.document_id == document.id
    assert event.payload == {
        "tenant_id": str(tenant.id),
        "document_id": str(document.id),
    }

    result = await db_session.execute(
        select(OutboxEvent).where(OutboxEvent.id == event.id)
    )
    assert result.scalar_one_or_none() is not None


@pytest.mark.asyncio
async def test_queue_document_rollback_is_atomic(db_session):
    # Arrange
    tenant = Tenant(
        name="Rollback Test Tenant",
        slug=f"rollback-test-{uuid.uuid4().hex[:8]}",
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        full_name="Rollback Test User",
        hashed_password="test-hash",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    document = Document(
        tenant_id=tenant.id,
        uploaded_by=user.id,
        filename="rollback-test.txt",
        storage_key=f"{tenant.id}/{uuid.uuid4()}.txt",
        storage_provider="local",
        content_type="text/plain",
        file_size=100,
        checksum="b" * 64,
        status="uploaded",
        document_metadata={},
    )
    db_session.add(document)
    await db_session.commit()

    document_id = document.id
    tenant_id = tenant.id

    # Act
    await queue_document_for_processing(
        db=db_session,
        tenant_id=tenant_id,
        document_id=document_id,
        expected_status="uploaded",
    )

    await db_session.flush()
    await db_session.rollback()

    # Assert: reload persisted state
    persisted_document = await db_session.get(Document, document_id)

    assert persisted_document.status == "uploaded"

    result = await db_session.execute(
        select(OutboxEvent).where(
            OutboxEvent.tenant_id == tenant_id,
            OutboxEvent.document_id == document_id,
        )
    )

    assert result.scalars().all() == []

@pytest.mark.asyncio
async def test_failed_document_can_be_requeued(db_session):
    tenant = Tenant(
        name="Retry Test Tenant",
        slug=f"retry-test-{uuid.uuid4().hex[:8]}",
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        full_name="Retry Test User",
        hashed_password="test-hash",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    document = Document(
        tenant_id=tenant.id,
        uploaded_by=user.id,
        filename="retry-test.txt",
        storage_key=f"{tenant.id}/{uuid.uuid4()}.txt",
        storage_provider="local",
        content_type="text/plain",
        file_size=100,
        checksum="c" * 64,
        status="failed",
        document_metadata={},
    )
    db_session.add(document)
    await db_session.flush()

    event = await queue_document_for_processing(
        db=db_session,
        tenant_id=tenant.id,
        document_id=document.id,
        expected_status="failed",
    )

    await db_session.flush()
    await db_session.refresh(document)

    assert document.status == "queued"
    assert event.status == "pending"
    assert event.event_type == DOCUMENT_PROCESS_EVENT
    assert event.document_id == document.id
    assert event.tenant_id == tenant.id
from app.services.document_management import InvalidDocumentStatusTransition


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "initial_status",
    ["queued", "processing", "indexed", "archived"],
)
async def test_invalid_document_status_cannot_be_queued(
    db_session,
    initial_status,
):
    tenant = Tenant(
        name="Invalid Queue Test Tenant",
        slug=f"invalid-queue-{uuid.uuid4().hex[:8]}",
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        full_name="Invalid Queue Test User",
        hashed_password="test-hash",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    document = Document(
        tenant_id=tenant.id,
        uploaded_by=user.id,
        filename="invalid-queue.txt",
        storage_key=f"{tenant.id}/{uuid.uuid4()}.txt",
        storage_provider="local",
        content_type="text/plain",
        file_size=100,
        checksum="d" * 64,
        status=initial_status,
        document_metadata={},
    )
    db_session.add(document)
    await db_session.flush()

    with pytest.raises(InvalidDocumentStatusTransition):
        await queue_document_for_processing(
            db=db_session,
            tenant_id=tenant.id,
            document_id=document.id,
            expected_status=initial_status,
        )

    result = await db_session.execute(
        select(OutboxEvent).where(
            OutboxEvent.document_id == document.id
        )
    )
    assert result.scalars().all() == []

@pytest.mark.asyncio
async def test_only_one_request_can_queue_document(
    db_engine,
):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    # Arrange: create tenant, user, and document.
    async with session_factory() as session:
        tenant = Tenant(
            name="Outbox Concurrency Tenant",
            slug=f"outbox-concurrency-{uuid.uuid4().hex[:8]}",
            is_active=True,
        )
        session.add(tenant)
        await session.flush()

        user = User(
            tenant_id=tenant.id,
            email=f"{uuid.uuid4().hex[:8]}@example.com",
            full_name="Concurrency Test User",
            hashed_password="test-hash",
            is_active=True,
        )
        session.add(user)
        await session.flush()

        document = Document(
            tenant_id=tenant.id,
            uploaded_by=user.id,
            filename="concurrent-queue.txt",
            storage_key=f"{tenant.id}/{uuid.uuid4()}.txt",
            storage_provider="local",
            content_type="text/plain",
            file_size=100,
            checksum="e" * 64,
            status="uploaded",
            document_metadata={},
        )
        session.add(document)
        await session.commit()

        tenant_id = tenant.id
        document_id = document.id

    first_request_queued = asyncio.Event()
    release_first_request = asyncio.Event()
    second_request_started = asyncio.Event()

    # Request 1: queue document and hold its transaction.
    async def first_request():
        async with session_factory() as session:
            event = await queue_document_for_processing(
                db=session,
                tenant_id=tenant_id,
                document_id=document_id,
                expected_status="uploaded",
            )

            first_request_queued.set()

            await asyncio.wait_for(
                release_first_request.wait(),
                timeout=10,
            )

            await session.commit()
            return event.id

    # Request 2: attempt to queue the same document.
    async def second_request():
        async with session_factory() as session:
            second_request_started.set()

            return await queue_document_for_processing(
                db=session,
                tenant_id=tenant_id,
                document_id=document_id,
                expected_status="uploaded",
            )

    first_task = asyncio.create_task(first_request())

    try:
        await asyncio.wait_for(
            first_request_queued.wait(),
            timeout=5,
        )

        second_task = asyncio.create_task(second_request())

        await asyncio.wait_for(
            second_request_started.wait(),
            timeout=5,
        )

    finally:
        release_first_request.set()

    first_event_id = await first_task

    with pytest.raises(InvalidDocumentStatusTransition):
        await second_task

    # Verify exactly one event exists.
    async with session_factory() as session:
        document_query = await session.execute(
            select(Document).where(Document.id == document_id)
        )
        persisted_document = document_query.scalar_one()

        assert persisted_document.status == "queued"

        event_query = await session.execute(
            select(func.count())
            .select_from(OutboxEvent)
            .where(
                OutboxEvent.tenant_id == tenant_id,
                OutboxEvent.document_id == document_id,
            )
        )

        assert event_query.scalar_one() == 1

        event = await session.get(OutboxEvent, first_event_id)
        assert event is not None
        assert event.status == "pending"