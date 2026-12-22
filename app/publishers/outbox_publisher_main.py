import asyncio
import logging
import signal
import socket
from uuid import uuid4

from app.core.config import settings
from app.db.redis import close_redis
from app.db.session import engine, AsyncSessionLocal
from app.services.outbox_publisher import publish_outbox_events


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)

PUBLISHER_ID = f"outbox-{socket.gethostname()}-{uuid4().hex[:8]}"

POLL_INTERVAL = getattr(
    settings,
    "OUTBOX_POLL_INTERVAL_SECONDS",
    2,
)


async def run_publisher() -> None:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def handle_shutdown(signum, frame):
        logger.info(
            "Shutdown signal received: %s",
            signal.Signals(signum).name,
        )
        loop.call_soon_threadsafe(stop_event.set)

    registered_signals = []

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            previous = signal.signal(sig, handle_shutdown)
            registered_signals.append((sig, previous))
        except (OSError, ValueError, NotImplementedError):
            logger.warning("Could not register signal: %s", sig)

    logger.info(
        "Starting Outbox Publisher: publisher_id=%s",
        PUBLISHER_ID,
    )

    try:
        while not stop_event.is_set():
            try:
                result = await publish_outbox_events(
                    AsyncSessionLocal,
                    publisher_id=PUBLISHER_ID,
                )

                if result["claimed"] > 0:
                    logger.info(
                        "Outbox batch: claimed=%s published=%s failed=%s",
                        result["claimed"],
                        result["published"],
                        result["failed"],
                    )

            except Exception:
                logger.exception("Outbox publisher iteration failed")

            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=POLL_INTERVAL,
                )
            except asyncio.TimeoutError:
                pass

    finally:
        logger.info("Closing publisher resources")

        try:
            await close_redis()
        finally:
            await engine.dispose()

            for sig, previous in registered_signals:
                signal.signal(sig, previous)

        logger.info("Outbox Publisher shutdown complete")


def main() -> None:
    try:
        asyncio.run(run_publisher())
    except KeyboardInterrupt:
        logger.info("Publisher interrupted by keyboard")
    except Exception:
        logger.exception("Outbox Publisher terminated")
        raise


if __name__ == "__main__":
    main()