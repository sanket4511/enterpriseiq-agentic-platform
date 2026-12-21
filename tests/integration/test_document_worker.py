import json
import uuid
import asyncio
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.document import Document
from app.models.outbox_event import OutboxEvent
from app.services import document_worker

from tests.integration.test_outbox_publisher import create_pending_event
from sqlalchemy.exc import OperationalError, IntegrityError

from app.services.document_extraction import DocumentExtractionError
from app.services.document_processor import (
    PermanentDocumentProcessingError,
    TransientDocumentProcessingError,
)
from app.services.worker_retry import classify_processing_error


def test_extraction_error_is_permanent():
    error = DocumentExtractionError("Invalid PDF")

    assert classify_processing_error(error) == FailureType.PERMANENT


def test_database_operational_error_is_transient():
    error = OperationalError("connection", {}, Exception())

    assert classify_processing_error(error) == FailureType.TRANSIENT


def test_database_integrity_error_is_permanent():
    error = IntegrityError("constraint", {}, Exception())

    assert classify_processing_error(error) == FailureType.PERMANENT


def test_explicit_transient_error_is_transient():
    error = TransientDocumentProcessingError("Database unavailable")

    assert classify_processing_error(error) == FailureType.TRANSIENT


def test_explicit_permanent_error_is_permanent():
    error = PermanentDocumentProcessingError("Invalid document")

    assert classify_processing_error(error) == FailureType.PERMANENT

@pytest.mark.asyncio
async def test_process_valid_document_message(
    db_engine,
    monkeypatch,
):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    # 1. Create a queued document and its outbox event.
    event_id = await create_pending_event(session_factory)

    # 2. Retrieve the event details.
    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        message_data = {
            "event_id": str(event.id),
            "event_type": event.event_type,
            "tenant_id": str(event.tenant_id),
            "document_id": str(event.document_id),
            "payload": json.dumps(event.payload),
        }

        document_id = event.document_id
        tenant_id = event.tenant_id

    # 3. Mock the actual document processor.
    async def fake_process_document(
        db,
        tenant_id,
        document_id,
        worker_id,
    ):
        await db.execute(
            update(Document)
            .where(
                Document.id == document_id,
                Document.tenant_id == tenant_id,
            )
            .values(status="indexed")
        )

        await db.commit()

    monkeypatch.setattr(
        document_worker,
        "process_document",
        fake_process_document,
    )

    # 4. Process the Redis message.
    handled = await document_worker.process_document_message(
        message_data=message_data,
        worker_id="test-worker-01",
        session_factory=session_factory,
    )

    # 5. Verify successful handling.
    assert handled is True

    # 6. Verify document status.
    async with session_factory() as db:
        result = await db.execute(
            select(Document).where(
                Document.id == document_id,
                Document.tenant_id == tenant_id,
            )
        )

        document = result.scalar_one()

        assert document.status == "indexed"

@pytest.mark.asyncio
async def test_duplicate_event_does_not_reprocess_indexed_document(
    db_engine,
    monkeypatch,
):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        message_data = {
            "event_id": str(event.id),
            "event_type": event.event_type,
            "tenant_id": str(event.tenant_id),
            "document_id": str(event.document_id),
            "payload": json.dumps(event.payload),
        }

        document_id = event.document_id
        tenant_id = event.tenant_id

        # Simulate a document already processed.
        await db.execute(
            update(Document)
            .where(
                Document.id == document_id,
                Document.tenant_id == tenant_id,
            )
            .values(status="indexed")
        )

        await db.commit()

    # Track whether the processor gets called.
    processor_calls = 0

    async def fake_process_document(**kwargs):
        nonlocal processor_calls
        processor_calls += 1

    monkeypatch.setattr(
        document_worker,
        "process_document",
        fake_process_document,
    )

    # Deliver the same event twice.
    first_result = await document_worker.process_document_message(
        message_data=message_data,
        worker_id="test-worker-01",
        session_factory=session_factory,
    )

    second_result = await document_worker.process_document_message(
        message_data=message_data,
        worker_id="test-worker-01",
        session_factory=session_factory,
    )

    assert first_result is True
    assert second_result is True

    # Indexed documents must not be processed again.
    assert processor_calls == 0

@pytest.mark.asyncio
async def test_invalid_event_type_is_rejected(db_engine, monkeypatch):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    tenant_id = uuid.uuid4()
    document_id = uuid.uuid4()

    message_data = {
        "event_id": str(uuid.uuid4()),
        "event_type": "document.delete",
        "tenant_id": str(tenant_id),
        "document_id": str(document_id),
        "payload": json.dumps({
            "tenant_id": str(tenant_id),
            "document_id": str(document_id),
        }),
    }

    processor_called = False

    async def fake_process_document(**kwargs):
        nonlocal processor_called
        processor_called = True

    monkeypatch.setattr(
        document_worker,
        "process_document",
        fake_process_document,
    )

    with pytest.raises(ValueError):
        await document_worker.process_document_message(
            message_data=message_data,
            worker_id="test-worker-01",
            session_factory=session_factory,
        )

    assert processor_called is False
@pytest.mark.asyncio
async def test_worker_rejects_document_from_another_tenant(
    db_engine,
    monkeypatch,
):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    # Create a legitimate document and event.
    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        actual_tenant_id = event.tenant_id
        document_id = event.document_id

        # Construct a message claiming another tenant owns it.
        fake_tenant_id = uuid.uuid4()

        message_data = {
            "event_id": str(event.id),
            "event_type": event.event_type,
            "tenant_id": str(fake_tenant_id),
            "document_id": str(document_id),
            "payload": json.dumps({
                "tenant_id": str(fake_tenant_id),
                "document_id": str(document_id),
            }),
        }

    processor_called = False

    async def fake_process_document(**kwargs):
        nonlocal processor_called
        processor_called = True

    monkeypatch.setattr(
        document_worker,
        "process_document",
        fake_process_document,
    )

    # Worker must reject the forged tenant ID.
    with pytest.raises(ValueError, match="Outbox event does not exist"):
        await document_worker.process_document_message(
            message_data=message_data,
            worker_id="test-worker-01",
            session_factory=session_factory,
        )

    assert processor_called is False

    # Verify the original document remains queued.
    async with session_factory() as db:
        result = await db.execute(
            select(Document).where(
                Document.id == document_id,
                Document.tenant_id == actual_tenant_id,
            )
        )

        document = result.scalar_one()

        assert document.status == "queued"
@pytest.mark.asyncio
async def test_worker_cannot_reclaim_active_processing_lease(
    db_engine,
):
    from app.services.document_management import (
        claim_document_for_processing,
        reclaim_expired_document,
        InvalidDocumentStatusTransition,
    )

    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        tenant_id = event.tenant_id
        document_id = event.document_id

        # Worker A claims the document.
        document = await claim_document_for_processing(
            db=db,
            tenant_id=tenant_id,
            document_id=document_id,
            worker_id="worker-A",
        )

        await db.commit()

        assert document.processing_worker_id == "worker-A"
        assert document.status == "processing"

    # Worker B attempts to steal the active lease.
    async with session_factory() as db:
        with pytest.raises(
            InvalidDocumentStatusTransition,
            match="not eligible for lease recovery",
        ):
            await reclaim_expired_document(
                db=db,
                tenant_id=tenant_id,
                document_id=document_id,
                new_worker_id="worker-B",
            )

    # Verify Worker A still owns the lease.
    async with session_factory() as db:
        document = await db.get(Document, document_id)

        assert document.status == "processing"
        assert document.processing_worker_id == "worker-A"


@pytest.mark.asyncio
async def test_worker_can_reclaim_expired_processing_lease(
    db_engine,
):
    from sqlalchemy import update, func, text

    from app.core.config import settings
    from app.services.document_management import (
        claim_document_for_processing,
        reclaim_expired_document,
    )

    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        tenant_id = event.tenant_id
        document_id = event.document_id

        # Worker A claims the document.
        await claim_document_for_processing(
            db=db,
            tenant_id=tenant_id,
            document_id=document_id,
            worker_id="worker-A",
        )

        await db.commit()

        # Simulate an expired heartbeat.
        await db.execute(
            update(Document)
            .where(
                Document.id == document_id,
                Document.tenant_id == tenant_id,
            )
            .values(
                processing_heartbeat_at=(
                    func.now()
                    - text(
                        f"INTERVAL '{settings.DOCUMENT_PROCESSING_LEASE_SECONDS + 10} seconds'"
                    )
                )
            )
        )

        await db.commit()

    # Worker B reclaims the expired document.
    async with session_factory() as db:
        document = await reclaim_expired_document(
            db=db,
            tenant_id=tenant_id,
            document_id=document_id,
            new_worker_id="worker-B",
        )

        await db.commit()

        assert document.status == "processing"
        assert document.processing_worker_id == "worker-B"

@pytest.mark.asyncio
async def test_stale_worker_cannot_complete_reclaimed_document(db_engine):
    from sqlalchemy import update, func, text

    from app.core.config import settings
    from app.services.document_management import (
        claim_document_for_processing,
        reclaim_expired_document,
        transition_document_status_for_worker,
        InvalidDocumentStatusTransition,
    )

    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        tenant_id = event.tenant_id
        document_id = event.document_id

        # Worker A claims the document.
        await claim_document_for_processing(
            db=db,
            tenant_id=tenant_id,
            document_id=document_id,
            worker_id="worker-A",
        )
        await db.commit()

        # Simulate Worker A's lease expiring.
        await db.execute(
            update(Document)
            .where(
                Document.id == document_id,
                Document.tenant_id == tenant_id,
            )
            .values(
                processing_heartbeat_at=(
                    func.now()
                    - text(
                        f"INTERVAL '{settings.DOCUMENT_PROCESSING_LEASE_SECONDS + 10} seconds'"
                    )
                )
            )
        )
        await db.commit()

    # Worker B reclaims the expired document.
    async with session_factory() as db:
        await reclaim_expired_document(
            db=db,
            tenant_id=tenant_id,
            document_id=document_id,
            new_worker_id="worker-B",
        )
        await db.commit()

    # Worker A attempts to mark the document indexed.
    async with session_factory() as db:
        with pytest.raises(
            InvalidDocumentStatusTransition,
            match="Worker does not own a valid processing lease",
        ):
            await transition_document_status_for_worker(
                db=db,
                tenant_id=tenant_id,
                document_id=document_id,
                worker_id="worker-A",
                expected_status="processing",
                new_status="indexed",
            )

    # Verify Worker B still owns the document.
    async with session_factory() as db:
        document = await db.get(Document, document_id)

        assert document.status == "processing"
        assert document.processing_worker_id == "worker-B"
@pytest.mark.asyncio
async def test_consumer_advances_xautoclaim_cursor_across_pages(
    monkeypatch,
):
    import asyncio

    from app.services import document_worker

    cursors_received = []
    acknowledged_messages = []

    responses = [
        ("100-0", [("1-0", {"event_id": "event-1"})], []),
        ("200-0", [("2-0", {"event_id": "event-2"})], []),
        ("0-0", [], []),
    ]

    async def fake_ensure_group():
        pass

    async def fake_claim_pending_document_messages(
        consumer_name=None,
        min_idle_ms=None,
        count=None,
        start_id="0-0",
    ):
        cursors_received.append(start_id)
        return responses[len(cursors_received) - 1]

    async def fake_process_document_message(**kwargs):
        return True

    async def fake_acknowledge_document_message(message_id):
        acknowledged_messages.append(message_id)
        return 1

    async def fake_read_document_messages(**kwargs):
        raise asyncio.CancelledError

    monkeypatch.setattr(
        document_worker,
        "ensure_document_consumer_group",
        fake_ensure_group,
    )

    monkeypatch.setattr(
        document_worker,
        "claim_pending_document_messages",
        fake_claim_pending_document_messages,
    )

    monkeypatch.setattr(
        document_worker,
        "process_document_message",
        fake_process_document_message,
    )

    monkeypatch.setattr(
        document_worker,
        "acknowledge_document_message",
        fake_acknowledge_document_message,
    )

    monkeypatch.setattr(
        document_worker,
        "read_document_messages",
        fake_read_document_messages,
    )

    with pytest.raises(asyncio.CancelledError):
        await document_worker.consume_document_messages(
            worker_id="test-worker",
        )

    assert cursors_received == [
        "0-0",
        "100-0",
        "200-0",
    ]

    assert acknowledged_messages == [
        "1-0",
        "2-0",
    ]

@pytest.mark.parametrize(
    "message_data",
    [
        {},
        {
            "event_id": "invalid-uuid",
            "event_type": "document.process",
            "tenant_id": str(uuid.uuid4()),
            "document_id": str(uuid.uuid4()),
            "payload": "{}",
        },
        {
            "event_id": str(uuid.uuid4()),
            "event_type": "document.process",
            "tenant_id": str(uuid.uuid4()),
            "document_id": str(uuid.uuid4()),
            "payload": "{invalid-json",
        },
        {
            "event_id": str(uuid.uuid4()),
            "event_type": "document.process",
            "tenant_id": str(uuid.uuid4()),
            "document_id": str(uuid.uuid4()),
            "payload": "{}",
        },
    ],
)
def test_parser_rejects_malformed_messages(message_data):
    with pytest.raises(ValueError):
        document_worker.parse_document_message(message_data)


def test_parser_rejects_payload_tenant_mismatch():
    tenant_id = uuid.uuid4()
    document_id = uuid.uuid4()

    message_data = {
        "event_id": str(uuid.uuid4()),
        "event_type": "document.process",
        "tenant_id": str(tenant_id),
        "document_id": str(document_id),
        "payload": json.dumps({
            "tenant_id": str(uuid.uuid4()),
            "document_id": str(document_id),
        }),
    }

    with pytest.raises(
        ValueError,
        match="Tenant ID mismatch",
    ):
        document_worker.parse_document_message(message_data)

@pytest.mark.asyncio
async def test_worker_rejects_unknown_outbox_event(
    db_engine,
):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        message_data = {
            "event_id": str(uuid.uuid4()),
            "event_type": event.event_type,
            "tenant_id": str(event.tenant_id),
            "document_id": str(event.document_id),
            "payload": json.dumps(event.payload),
        }

    with pytest.raises(
        ValueError,
        match="Outbox event does not exist",
    ):
        await document_worker.process_document_message(
            message_data=message_data,
            worker_id="test-worker-01",
            session_factory=session_factory,
        )


@pytest.mark.asyncio
async def test_worker_rejects_outbox_event_document_mismatch(
    db_engine,
):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    async with session_factory() as db:
        event = await db.get(OutboxEvent, event_id)

        fake_document_id = uuid.uuid4()

        message_data = {
            "event_id": str(event.id),
            "event_type": event.event_type,
            "tenant_id": str(event.tenant_id),
            "document_id": str(fake_document_id),
            "payload": json.dumps({
                "tenant_id": str(event.tenant_id),
                "document_id": str(fake_document_id),
            }),
        }

    with pytest.raises(
        ValueError,
        match="Outbox event document mismatch",
    ):
        await document_worker.process_document_message(
            message_data=message_data,
            worker_id="test-worker-01",
            session_factory=session_factory,
        )

from app.services.worker_retry import (
    FailureType,
    calculate_retry_delay,
    get_next_retry_count,
    should_move_to_dlq,
)


def test_retry_count_increments_correctly():
    assert get_next_retry_count({}) == 1
    assert get_next_retry_count({"_retry_count": "1"}) == 2
    assert get_next_retry_count({"_retry_count": "4"}) == 5


def test_retry_count_rejects_invalid_values():
    import pytest

    with pytest.raises(ValueError):
        get_next_retry_count({"_retry_count": "invalid"})


def test_retry_count_rejects_negative_values():
    import pytest

    with pytest.raises(ValueError):
        get_next_retry_count({"_retry_count": "-1"})


def test_retry_delay_uses_exponential_backoff():
    assert calculate_retry_delay(1) == 5
    assert calculate_retry_delay(2) == 10
    assert calculate_retry_delay(3) == 20
    assert calculate_retry_delay(4) == 40


def test_retry_delay_respects_maximum():
    assert calculate_retry_delay(10) == 300


def test_permanent_failure_goes_to_dlq():
    assert should_move_to_dlq(
        1,
        FailureType.PERMANENT,
    ) is True


def test_transient_failure_respects_max_attempts():
    assert should_move_to_dlq(
        4,
        FailureType.TRANSIENT,
    ) is False

    assert should_move_to_dlq(
        5,
        FailureType.TRANSIENT,
    ) is True

@pytest.mark.asyncio
async def test_worker_stops_when_shutdown_requested_while_idle(
    monkeypatch,
):
    stop_event = asyncio.Event()

    async def fake_ensure_group():
        pass

    async def fake_dispatch_due_retries(batch_size):
        return 0

    async def fake_claim_pending_messages(**kwargs):
        return ("0-0", [])

    async def fake_read_messages(**kwargs):
        # Simulate a shutdown signal while waiting for new messages.
        stop_event.set()
        return []

    monkeypatch.setattr(
        document_worker,
        "ensure_document_consumer_group",
        fake_ensure_group,
    )
    monkeypatch.setattr(
        document_worker,
        "dispatch_due_retries",
        fake_dispatch_due_retries,
    )
    monkeypatch.setattr(
        document_worker,
        "claim_pending_document_messages",
        fake_claim_pending_messages,
    )
    monkeypatch.setattr(
        document_worker,
        "read_document_messages",
        fake_read_messages,
    )

    await asyncio.wait_for(
        document_worker.consume_document_messages(
            worker_id="shutdown-test-worker",
            stop_event=stop_event,
        ),
        timeout=2,
    )

    assert stop_event.is_set()


@pytest.mark.asyncio
async def test_worker_finishes_current_message_before_shutdown(
    monkeypatch,
):
    stop_event = asyncio.Event()
    processed_messages = []
    acknowledged_messages = []

    async def fake_ensure_group():
        pass

    async def fake_dispatch_due_retries(batch_size):
        return 0

    async def fake_claim_pending_messages(**kwargs):
        return ("0-0", [])

    async def fake_read_messages(**kwargs):
        return [
            (
                "enterpriseiq:document-processing",
                [
                    ("message-1", {"event_id": "event-1"}),
                    ("message-2", {"event_id": "event-2"}),
                ],
            )
        ]

    async def fake_process_document_message(
        message_data,
        worker_id,
    ):
        processed_messages.append(message_data["event_id"])

        # Request shutdown during the first message.
        stop_event.set()

        return True

    async def fake_acknowledge(message_id):
        acknowledged_messages.append(message_id)
        return 1

    monkeypatch.setattr(
        document_worker,
        "ensure_document_consumer_group",
        fake_ensure_group,
    )
    monkeypatch.setattr(
        document_worker,
        "dispatch_due_retries",
        fake_dispatch_due_retries,
    )
    monkeypatch.setattr(
        document_worker,
        "claim_pending_document_messages",
        fake_claim_pending_messages,
    )
    monkeypatch.setattr(
        document_worker,
        "read_document_messages",
        fake_read_messages,
    )
    monkeypatch.setattr(
        document_worker,
        "process_document_message",
        fake_process_document_message,
    )
    monkeypatch.setattr(
        document_worker,
        "acknowledge_document_message",
        fake_acknowledge,
    )

    await asyncio.wait_for(
        document_worker.consume_document_messages(
            worker_id="shutdown-test-worker",
            stop_event=stop_event,
        ),
        timeout=2,
    )

    assert processed_messages == ["event-1"]
    assert acknowledged_messages == ["message-1"]
    assert stop_event.is_set()