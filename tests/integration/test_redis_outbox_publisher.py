
import uuid

import pytest
import pytest_asyncio
import redis.asyncio as redis

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import settings
from app.services import outbox_publisher

from tests.integration.test_outbox_publisher import create_pending_event


@pytest_asyncio.fixture
async def isolated_redis_client(monkeypatch):
    """Create a fresh Redis client for the current event loop."""

    client = redis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
    )

    monkeypatch.setattr(
        outbox_publisher,
        "redis_client",
        client,
    )

    try:
        yield client
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_publish_outbox_event_to_redis(
    db_engine,
    isolated_redis_client,
):
    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    event_id = await create_pending_event(session_factory)

    result = await outbox_publisher.publish_outbox_events(
        session_factory,
        publisher_id=f"test-publisher-{uuid.uuid4()}",
        batch_size=1,
    )

    assert result["claimed"] == 1
    assert result["published"] == 1
    assert result["failed"] == 0

    messages = await isolated_redis_client.xrange(
        settings.OUTBOX_REDIS_STREAM,
        min="-",
        max="+",
    )

    matching_messages = [
        message
        for message_id, message in messages
        if message["event_id"] == str(event_id)
    ]

    assert len(matching_messages) == 1
    assert matching_messages[0]["event_type"] == "document.process"
