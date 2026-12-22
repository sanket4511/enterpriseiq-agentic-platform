import redis.asyncio as redis

from app.core.config import settings


redis_client = redis.from_url(
    settings.REDIS_URL,
    encoding="utf-8",
    decode_responses=True,

    # Allow Redis blocking commands to complete.
    socket_timeout=15,

    # Maximum time allowed to establish a connection.
    socket_connect_timeout=5,
)


async def get_redis():
    return redis_client


async def close_redis():
    await redis_client.aclose()