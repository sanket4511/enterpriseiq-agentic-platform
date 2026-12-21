import json
import time
import uuid

import pytest
import pytest_asyncio
import redis.asyncio as redis

from app.core.config import settings
from app.services import worker_retry


@pytest_asyncio.fixture
async def retry_redis(monkeypatch):
    """Create an isolated Redis client and unique keys per test."""

    client = redis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
    )

    suffix = uuid.uuid4().hex

    source_stream = f"test:retry:source:{suffix}"
    dlq_stream = f"test:retry:dlq:{suffix}"
    retry_zset = f"test:retry:zset:{suffix}"
    retry_payloads = f"{retry_zset}:payloads"
    consumer_group = f"test:retry:group:{suffix}"

    monkeypatch.setattr(
        settings,
        "OUTBOX_REDIS_STREAM",
        source_stream,
    )
    monkeypatch.setattr(
        settings,
        "DOCUMENT_WORKER_DLQ_STREAM",
        dlq_stream,
    )
    monkeypatch.setattr(
        settings,
        "DOCUMENT_WORKER_RETRY_ZSET",
        retry_zset,
    )
    monkeypatch.setattr(
        settings,
        "OUTBOX_REDIS_CONSUMER_GROUP",
        consumer_group,
    )
    monkeypatch.setattr(
        worker_retry,
        "redis_client",
        client,
    )

    await client.xgroup_create(
        source_stream,
        consumer_group,
        id="0",
        mkstream=True,
    )

    try:
        yield {
            "client": client,
            "source_stream": source_stream,
            "dlq_stream": dlq_stream,
            "retry_zset": retry_zset,
            "retry_payloads": retry_payloads,
            "consumer_group": consumer_group,
        }
    finally:
        await client.delete(
            source_stream,
            dlq_stream,
            retry_zset,
            retry_payloads,
        )
        await client.aclose()


async def create_pending_message(redis_context, message_data):
    """Add a message and deliver it to the consumer group."""

    client = redis_context["client"]
    stream = redis_context["source_stream"]
    group = redis_context["consumer_group"]

    message_id = await client.xadd(
        stream,
        message_data,
    )

    result = await client.xreadgroup(
        groupname=group,
        consumername="retry-test-consumer",
        streams={stream: ">"},
        count=1,
    )

    assert result

    return message_id


def valid_message():
    tenant_id = str(uuid.uuid4())
    document_id = str(uuid.uuid4())

    return {
        "event_id": str(uuid.uuid4()),
        "event_type": "document.process",
        "tenant_id": tenant_id,
        "document_id": document_id,
        "payload": json.dumps({
            "tenant_id": tenant_id,
            "document_id": document_id,
        }),
    }


@pytest.mark.asyncio
async def test_schedule_retry_acknowledges_original_message(
    retry_redis,
):
    message_data = valid_message()

    message_id = await create_pending_message(
        retry_redis,
        message_data,
    )

    delay = await worker_retry.schedule_document_retry(
        message_id,
        message_data,
        delivery_count=1,
    )

    client = retry_redis["client"]

    assert delay == 5

    pending = await client.xpending(
        retry_redis["source_stream"],
        retry_redis["consumer_group"],
    )

    assert pending["pending"] == 0

    scheduled = await client.zscore(
        retry_redis["retry_zset"],
        message_id,
    )

    assert scheduled is not None

    stored_payload = await client.hget(
        retry_redis["retry_payloads"],
        message_id,
    )

    assert stored_payload is not None

    decoded = json.loads(stored_payload)

    assert decoded["_retry_count"] == "1"


@pytest.mark.asyncio
async def test_retry_is_not_scheduled_if_message_is_not_pending(
    retry_redis,
):
    message_data = valid_message()

    message_id = await retry_redis["client"].xadd(
        retry_redis["source_stream"],
        message_data,
    )

    result = await worker_retry.schedule_document_retry(
        message_id,
        message_data,
        delivery_count=1,
    )

    assert result == 0

    assert await retry_redis["client"].zscore(
        retry_redis["retry_zset"],
        message_id,
    ) is None


@pytest.mark.asyncio
async def test_move_message_to_dlq_acknowledges_original(
    retry_redis,
):
    message_data = valid_message()

    message_id = await create_pending_message(
        retry_redis,
        message_data,
    )

    result = await worker_retry.move_message_to_dlq(
        message_id,
        message_data,
        "Permanent processing failure",
        1,
    )

    assert result == 1

    pending = await retry_redis["client"].xpending(
        retry_redis["source_stream"],
        retry_redis["consumer_group"],
    )

    assert pending["pending"] == 0

    dlq_messages = await retry_redis["client"].xrange(
        retry_redis["dlq_stream"],
    )

    assert len(dlq_messages) == 1

    assert (
        dlq_messages[0][1]["original_message_id"]
        == message_id
    )


@pytest.mark.asyncio
async def test_duplicate_dlq_operation_does_not_duplicate_message(
    retry_redis,
):
    message_data = valid_message()

    message_id = await create_pending_message(
        retry_redis,
        message_data,
    )

    first_result = await worker_retry.move_message_to_dlq(
        message_id,
        message_data,
        "Permanent processing failure",
        1,
    )

    second_result = await worker_retry.move_message_to_dlq(
        message_id,
        message_data,
        "Permanent processing failure",
        1,
    )

    assert first_result == 1
    assert second_result == 0

    dlq_messages = await retry_redis["client"].xrange(
        retry_redis["dlq_stream"],
    )

    assert len(dlq_messages) == 1


@pytest.mark.asyncio
async def test_dispatch_due_retry_preserves_string_payload(
    retry_redis,
):
    message_data = valid_message()

    message_id = await create_pending_message(
        retry_redis,
        message_data,
    )

    await worker_retry.schedule_document_retry(
        message_id,
        message_data,
        delivery_count=1,
    )

    client = retry_redis["client"]

    # Make the scheduled retry immediately due.
    await client.zadd(
        retry_redis["retry_zset"],
        {message_id: 0},
    )

    dispatched = await worker_retry.dispatch_due_retries(
        batch_size=10,
    )

    assert dispatched == 1

    messages = await client.xrange(
        retry_redis["source_stream"],
    )

    # Original message plus the newly dispatched retry.
    assert len(messages) == 2

    retry_message = messages[-1][1]

    assert retry_message["event_type"] == "document.process"

    payload = json.loads(retry_message["payload"])

    assert payload["tenant_id"] == message_data["tenant_id"]

    assert retry_message["_retry_count"] == "1"

    assert await client.zscore(
        retry_redis["retry_zset"],
        message_id,
    ) is None

    assert await client.hget(
        retry_redis["retry_payloads"],
        message_id,
    ) is None


@pytest.mark.asyncio
async def test_dispatch_quarantines_malformed_retry_payload(
    retry_redis,
):
    client = retry_redis["client"]

    message_id = "malformed-retry-message"

    await client.zadd(
        retry_redis["retry_zset"],
        {message_id: 0},
    )

    await client.hset(
        retry_redis["retry_payloads"],
        message_id,
        "{invalid-json",
    )

    dispatched = await worker_retry.dispatch_due_retries(
        batch_size=10,
    )

    assert dispatched == 0

    dlq_messages = await client.xrange(
        retry_redis["dlq_stream"],
    )

    assert len(dlq_messages) == 1

    assert (
        dlq_messages[0][1]["failure_reason"]
        == "Malformed retry payload"
    )

    assert await client.zscore(
        retry_redis["retry_zset"],
        message_id,
    ) is None


@pytest.mark.asyncio
async def test_dispatch_removes_orphaned_retry_record(
    retry_redis,
):
    client = retry_redis["client"]

    message_id = "orphaned-retry-message"

    await client.zadd(
        retry_redis["retry_zset"],
        {message_id: 0},
    )

    dispatched = await worker_retry.dispatch_due_retries(
        batch_size=10,
    )

    assert dispatched == 0

    assert await client.zscore(
        retry_redis["retry_zset"],
        message_id,
    ) is None


@pytest.mark.asyncio
async def test_dispatch_rejects_invalid_batch_size(
    retry_redis,
):
    with pytest.raises(ValueError):
        await worker_retry.dispatch_due_retries(0)

    with pytest.raises(ValueError):
        await worker_retry.dispatch_due_retries(-1)


@pytest.mark.asyncio
async def test_dlq_deduplication_key_has_configured_ttl(
    retry_redis,
):
    message_data = valid_message()

    message_id = await create_pending_message(
        retry_redis,
        message_data,
    )

    await worker_retry.move_message_to_dlq(
        message_id,
        message_data,
        "Permanent processing failure",
        1,
    )

    deduplication_key = (
        f"{retry_redis['dlq_stream']}:processed:{message_id}"
    )

    ttl = await retry_redis["client"].ttl(
        deduplication_key,
    )

    assert 0 < ttl <= settings.DOCUMENT_WORKER_DLQ_DEDUP_TTL_SECONDS