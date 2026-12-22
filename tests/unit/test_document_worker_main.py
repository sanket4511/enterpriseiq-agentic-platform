import pytest
from unittest.mock import AsyncMock
import asyncio
import signal
from unittest.mock import AsyncMock
from app.workers import document_worker_main


@pytest.mark.asyncio
async def test_run_worker_starts_and_stops_cleanly(monkeypatch):
    """Worker should start, stop, and release resources."""

    async def mock_consume_document_messages(
        worker_id=None,
        stop_event=None,
    ):
        assert stop_event is not None

    close_redis = AsyncMock()
    dispose = AsyncMock()

    monkeypatch.setattr(
        document_worker_main,
        "consume_document_messages",
        mock_consume_document_messages,
    )
    monkeypatch.setattr(
        document_worker_main,
        "close_redis",
        close_redis,
    )
    monkeypatch.setattr(
        document_worker_main,
        "engine",
        type("MockEngine", (), {"dispose": dispose})(),
    )

    await document_worker_main.run_worker()

    close_redis.assert_awaited_once()
    dispose.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_worker_closes_resources_after_consumer_failure(monkeypatch):
    """Resources must be released even when the consumer fails."""

    async def mock_consume_document_messages(
        worker_id=None,
        stop_event=None,
    ):
        raise RuntimeError("Simulated worker failure")

    close_redis = AsyncMock()
    dispose = AsyncMock()

    monkeypatch.setattr(
        document_worker_main,
        "consume_document_messages",
        mock_consume_document_messages,
    )
    monkeypatch.setattr(
        document_worker_main,
        "close_redis",
        close_redis,
    )
    monkeypatch.setattr(
        document_worker_main,
        "engine",
        type("MockEngine", (), {"dispose": dispose})(),
    )

    with pytest.raises(RuntimeError, match="Simulated worker failure"):
        await document_worker_main.run_worker()

    close_redis.assert_awaited_once()
    dispose.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_worker_disposes_engine_if_redis_cleanup_fails(monkeypatch):
    """PostgreSQL engine must be disposed even if Redis cleanup fails."""

    async def mock_consume_document_messages(
        worker_id=None,
        stop_event=None,
    ):
        pass

    close_redis = AsyncMock(
        side_effect=RuntimeError("Redis cleanup failed")
    )
    dispose = AsyncMock()

    monkeypatch.setattr(
        document_worker_main,
        "consume_document_messages",
        mock_consume_document_messages,
    )
    monkeypatch.setattr(
        document_worker_main,
        "close_redis",
        close_redis,
    )
    monkeypatch.setattr(
        document_worker_main,
        "engine",
        type("MockEngine", (), {"dispose": dispose})(),
    )

    with pytest.raises(RuntimeError, match="Redis cleanup failed"):
        await document_worker_main.run_worker()

    dispose.assert_awaited_once()

import asyncio
import signal
from unittest.mock import patch


@pytest.mark.asyncio
async def test_sigterm_sets_worker_stop_event(monkeypatch):
    """SIGTERM should signal the worker to stop."""

    captured = {}

    async def mock_consumer(worker_id=None, stop_event=None):
        captured["stop_event"] = stop_event

        # Simulate receiving SIGTERM.
        handler = captured["handler"]
        handler(signal.SIGTERM, None)

        # Allow call_soon_threadsafe to execute.
        await asyncio.sleep(0)

        assert stop_event.is_set()

    original_signal = signal.signal

    def mock_signal(sig, handler):
        if handler != signal.SIG_DFL and handler != signal.SIG_IGN:
            captured["handler"] = handler
        return original_signal(sig, signal.SIG_DFL)

    close_redis = AsyncMock()
    dispose = AsyncMock()

    monkeypatch.setattr(
        document_worker_main,
        "consume_document_messages",
        mock_consumer,
    )
    monkeypatch.setattr(document_worker_main, "close_redis", close_redis)
    monkeypatch.setattr(
        document_worker_main,
        "engine",
        type("MockEngine", (), {"dispose": dispose})(),
    )
    monkeypatch.setattr(document_worker_main.signal, "signal", mock_signal)

    await document_worker_main.run_worker()

    assert captured["stop_event"].is_set()
    close_redis.assert_awaited_once()
    dispose.assert_awaited_once()


@pytest.mark.asyncio
async def test_sigint_sets_worker_stop_event(monkeypatch):
    """SIGINT should signal the worker to stop."""

    captured = {}

    async def mock_consumer(worker_id=None, stop_event=None):
        captured["stop_event"] = stop_event
        captured["handler"](signal.SIGINT, None)
        await asyncio.sleep(0)

        assert stop_event.is_set()

    original_signal = signal.signal

    def mock_signal(sig, handler):
        if handler != signal.SIG_DFL and handler != signal.SIG_IGN:
            captured["handler"] = handler
        return original_signal(sig, signal.SIG_DFL)

    close_redis = AsyncMock()
    dispose = AsyncMock()

    monkeypatch.setattr(
        document_worker_main,
        "consume_document_messages",
        mock_consumer,
    )
    monkeypatch.setattr(document_worker_main, "close_redis", close_redis)
    monkeypatch.setattr(
        document_worker_main,
        "engine",
        type("MockEngine", (), {"dispose": dispose})(),
    )
    monkeypatch.setattr(document_worker_main.signal, "signal", mock_signal)

    await document_worker_main.run_worker()

    assert captured["stop_event"].is_set()
    close_redis.assert_awaited_once()
    dispose.assert_awaited_once()