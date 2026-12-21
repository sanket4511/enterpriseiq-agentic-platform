from datetime import datetime, timezone
from enum import StrEnum
import json
import logging
import math
import time

from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    TimeoutError as SQLAlchemyTimeoutError,
)

from app.core.config import settings
from app.db.redis import redis_client
from app.services.document_extraction import DocumentExtractionError
from app.services.document_processor import (
    PermanentDocumentProcessingError,
    TransientDocumentProcessingError,
)


logger = logging.getLogger(__name__)


class FailureType(StrEnum):
    TRANSIENT = "transient"
    PERMANENT = "permanent"


def classify_processing_error(error: Exception) -> FailureType:
    """Classify document-processing failures."""

    if isinstance(error, PermanentDocumentProcessingError):
        return FailureType.PERMANENT

    if isinstance(error, TransientDocumentProcessingError):
        return FailureType.TRANSIENT

    if isinstance(
        error,
        (DocumentExtractionError, ValueError, FileNotFoundError),
    ):
        return FailureType.PERMANENT

    if isinstance(error, IntegrityError):
        return FailureType.PERMANENT

    if isinstance(
        error,
        (OperationalError, SQLAlchemyTimeoutError),
    ):
        return FailureType.TRANSIENT

    return FailureType.PERMANENT


def calculate_retry_delay(delivery_count: int) -> int:
    """Calculate capped exponential retry delay."""

    if isinstance(delivery_count, bool) or not isinstance(
        delivery_count, int
    ):
        raise ValueError("Delivery count must be an integer")

    if delivery_count < 1:
        raise ValueError("Delivery count must be at least 1")

    base = settings.DOCUMENT_WORKER_RETRY_BASE_SECONDS
    maximum = settings.DOCUMENT_WORKER_RETRY_MAX_SECONDS

    if base < 1 or maximum < 1:
        raise ValueError("Retry delay settings must be positive")

    if base >= maximum:
        return maximum

    # Avoid calculating an unnecessarily large exponent.
    max_exponent = math.ceil(math.log2(maximum / base))

    exponent = min(delivery_count - 1, max_exponent)

    return min(base * (2 ** exponent), maximum)


def should_move_to_dlq(
    delivery_count: int,
    failure_type: FailureType,
) -> bool:
    """Determine whether a failed message belongs in the DLQ."""

    if failure_type == FailureType.PERMANENT:
        return True

    if delivery_count < 1:
        raise ValueError("Delivery count must be at least 1")

    return delivery_count >= settings.DOCUMENT_WORKER_MAX_DELIVERIES


async def move_message_to_dlq(
    message_id: str,
    message_data: dict,
    failure_reason: str,
    delivery_count: int,
) -> int:
    """
    Atomically move a pending Redis message to the DLQ.

    A deduplication marker is retained for the configured period.
    The original message must still be pending in the consumer group.
    """

    if not message_id:
        raise ValueError("Message ID cannot be empty")

    if not isinstance(message_data, dict):
        raise ValueError("Message data must be a dictionary")

    if delivery_count < 1:
        raise ValueError("Delivery count must be at least 1")

    ttl = settings.DOCUMENT_WORKER_DLQ_DEDUP_TTL_SECONDS

    if ttl < 1:
        raise ValueError("DLQ deduplication TTL must be positive")

    dlq_stream = settings.DOCUMENT_WORKER_DLQ_STREAM
    source_stream = settings.OUTBOX_REDIS_STREAM
    consumer_group = settings.OUTBOX_REDIS_CONSUMER_GROUP

    deduplication_key = f"{dlq_stream}:processed:{message_id}"

    original_message = json.dumps(message_data, default=str)

    failed_at = datetime.now(timezone.utc).isoformat()

    lua_script = """
    -- Confirm that the original message is still pending.
    local pending = redis.call(
        'XPENDING',
        KEYS[1],
        ARGV[6],
        ARGV[1],
        ARGV[1],
        1
    )

    if #pending == 0 then
        return 0
    end

    -- Check whether this message has already been moved.
    local existing = redis.call('EXISTS', KEYS[3])

    if existing == 0 then

        redis.call(
            'XADD',
            KEYS[2],
            '*',
            'original_message_id', ARGV[1],
            'original_message', ARGV[2],
            'failure_reason', ARGV[3],
            'delivery_count', ARGV[4],
            'failed_at', ARGV[5]
        )

        redis.call(
            'SET',
            KEYS[3],
            '1',
            'EX',
            ARGV[7]
        )
    end

    -- Acknowledge the original message.
    return redis.call(
        'XACK',
        KEYS[1],
        ARGV[6],
        ARGV[1]
    )
    """

    result = await redis_client.eval(
        lua_script,
        3,
        source_stream,
        dlq_stream,
        deduplication_key,
        message_id,
        original_message,
        failure_reason,
        str(delivery_count),
        failed_at,
        consumer_group,
        ttl,
    )

    return int(result)


async def get_message_delivery_count(message_id: str) -> int:
    """Retrieve Redis delivery count for a pending message."""

    pending_messages = await redis_client.xpending_range(
        name=settings.OUTBOX_REDIS_STREAM,
        groupname=settings.OUTBOX_REDIS_CONSUMER_GROUP,
        min=message_id,
        max=message_id,
        count=1,
    )

    if not pending_messages:
        return 0

    return int(pending_messages[0]["times_delivered"])


async def schedule_document_retry(
    message_id: str,
    message_data: dict,
    delivery_count: int,
) -> int:
    """
    Atomically schedule a retry and acknowledge the original message.

    The original message must still be pending. Redis Lua ensures
    the scheduling and acknowledgement happen as one operation.
    """

    if not message_id:
        raise ValueError("Message ID cannot be empty")

    if not isinstance(message_data, dict):
        raise ValueError("Message data must be a dictionary")

    delay = calculate_retry_delay(delivery_count)

    retry_at = time.time() + delay

    retry_payload = {
        **message_data,
        "_retry_count": str(delivery_count),
    }

    serialized_payload = json.dumps(
        retry_payload,
        default=str,
    )

    lua_script = """
    -- Verify that the message is pending before scheduling it.
    local pending = redis.call(
        'XPENDING',
        KEYS[3],
        ARGV[4],
        ARGV[2],
        ARGV[2],
        1
    )

    if #pending == 0 then
        return 0
    end

    -- Schedule the retry.
    redis.call(
        'ZADD',
        KEYS[1],
        ARGV[1],
        ARGV[2]
    )

    redis.call(
        'HSET',
        KEYS[2],
        ARGV[2],
        ARGV[3]
    )

    -- Acknowledge the original delivery.
    return redis.call(
        'XACK',
        KEYS[3],
        ARGV[4],
        ARGV[2]
    )
    """

    result = await redis_client.eval(
        lua_script,
        3,
        settings.DOCUMENT_WORKER_RETRY_ZSET,
        f"{settings.DOCUMENT_WORKER_RETRY_ZSET}:payloads",
        settings.OUTBOX_REDIS_STREAM,
        retry_at,
        message_id,
        serialized_payload,
        settings.OUTBOX_REDIS_CONSUMER_GROUP,
    )

    acknowledged = int(result)

    if acknowledged != 1:
        logger.warning(
            "Retry scheduling skipped because message %s "
            "was no longer pending",
            message_id,
        )

    return delay if acknowledged == 1 else 0


async def dispatch_due_retries(batch_size: int = 10) -> int:
    """
    Dispatch due retry messages.

    Valid messages are republished to the source stream.
    Malformed records are moved to the DLQ stream.
    Each record is validated before its Redis mutations.
    """

    if isinstance(batch_size, bool) or not isinstance(batch_size, int):
        raise ValueError("Batch size must be an integer")

    if batch_size < 1:
        raise ValueError("Batch size must be at least 1")

    lua_script = """
    local due_messages = redis.call(
        'ZRANGEBYSCORE',
        KEYS[1],
        '-inf',
        ARGV[1],
        'LIMIT',
        0,
        ARGV[2]
    )

    local dispatched = 0
    local quarantined = 0

    for _, message_id in ipairs(due_messages) do

        local raw_payload = redis.call(
            'HGET',
            KEYS[2],
            message_id
        )

        if not raw_payload then

            -- Remove orphaned schedule entries.
            redis.call('ZREM', KEYS[1], message_id)

            quarantined = quarantined + 1

        else

            -- Decode without allowing malformed JSON to abort the batch.
            local decode_ok, decoded = pcall(
                cjson.decode,
                raw_payload
            )

            local valid = false

            if decode_ok and type(decoded) == 'table' then

                valid =
                    type(decoded.event_id) == 'string'
                    and decoded.event_id ~= ''
                    and type(decoded.event_type) == 'string'
                    and decoded.event_type ~= ''
                    and type(decoded.tenant_id) == 'string'
                    and decoded.tenant_id ~= ''
                    and type(decoded.document_id) == 'string'
                    and decoded.document_id ~= ''
                    and (
                        type(decoded.payload) == 'table'
                        or type(decoded.payload) == 'string'
                    )
                    and (
                        type(decoded._retry_count) == 'string'
                        or type(decoded._retry_count) == 'number'
                    )

            end

            if valid then

                redis.call(
                    'XADD',
                    KEYS[3],
                    '*',
                    'event_id', decoded.event_id,
                    'event_type', decoded.event_type,
                    'tenant_id', decoded.tenant_id,
                    'document_id', decoded.document_id,
                    'payload',
                    (
                        type(decoded.payload) == 'string'
                        and decoded.payload
                        or cjson.encode(decoded.payload)
                    ),
                    '_retry_count', tostring(decoded._retry_count)
                )

                redis.call(
                    'HDEL',
                    KEYS[2],
                    message_id
                )

                redis.call(
                    'ZREM',
                    KEYS[1],
                    message_id
                )

                dispatched = dispatched + 1

            else

                -- Quarantine malformed retry data.
                redis.call(
                    'XADD',
                    KEYS[4],
                    '*',
                    'original_message_id', message_id,
                    'original_message', raw_payload,
                    'failure_reason', 'Malformed retry payload',
                    'failed_at', ARGV[1]
                )

                redis.call(
                    'HDEL',
                    KEYS[2],
                    message_id
                )

                redis.call(
                    'ZREM',
                    KEYS[1],
                    message_id
                )

                quarantined = quarantined + 1

            end
        end
    end

    return {dispatched, quarantined}
    """

    result = await redis_client.eval(
        lua_script,
        4,
        settings.DOCUMENT_WORKER_RETRY_ZSET,
        f"{settings.DOCUMENT_WORKER_RETRY_ZSET}:payloads",
        settings.OUTBOX_REDIS_STREAM,
        settings.DOCUMENT_WORKER_DLQ_STREAM,
        time.time(),
        batch_size,
    )

    dispatched = int(result[0])
    quarantined = int(result[1])

    if quarantined:
        logger.warning(
            "Quarantined %s malformed or orphaned retry records",
            quarantined,
        )

    return dispatched


def get_next_retry_count(message_data: dict) -> int:
    """Return the next application-level retry count."""

    raw_count = message_data.get("_retry_count", 0)

    if isinstance(raw_count, bool):
        raise ValueError("Invalid retry count in Redis message")

    try:
        current_count = int(raw_count)
    except (ValueError, TypeError) as exc:
        raise ValueError(
            "Invalid retry count in Redis message"
        ) from exc

    if current_count < 0:
        raise ValueError("Retry count cannot be negative")

    return current_count + 1