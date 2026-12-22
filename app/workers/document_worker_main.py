
import asyncio
import logging
import signal

from app.db.redis import close_redis
from app.db.session import engine
from app.services.document_worker import consume_document_messages


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)


async def run_worker() -> None:
    """
    Start the document worker and manage its lifecycle.

    Shutdown sequence:
      1. Receive SIGINT or SIGTERM.
      2. Signal the consumer to stop.
      3. Wait for the current message to finish.
      4. Close Redis and PostgreSQL resources.
    """

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def handle_shutdown(signum, frame):
        signal_name = signal.Signals(signum).name

        logger.info(
            "Shutdown signal received: %s",
            signal_name,
        )

        loop.call_soon_threadsafe(stop_event.set)

    registered_signals = []

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            previous_handler = signal.signal(
                sig,
                handle_shutdown,
            )
            registered_signals.append((sig, previous_handler))

        except (OSError, ValueError, NotImplementedError):
            logger.warning(
                "Could not register signal handler: %s",
                sig,
            )

    logger.info("Starting EnterpriseIQ document worker")

    try:
        await consume_document_messages(
            worker_id=None,
            stop_event=stop_event,
        )

    except asyncio.CancelledError:
        logger.warning("Worker task was cancelled")
        raise

    except Exception:
        logger.exception("Document worker terminated unexpectedly")
        raise

    finally:
        logger.info("Closing worker resources")

        try:
            await close_redis()
            logger.info("Redis connection closed")

        finally:
            await engine.dispose()
            logger.info("PostgreSQL engine disposed")

            for sig, previous_handler in registered_signals:
                signal.signal(sig, previous_handler)

        logger.info("Document worker shutdown complete")


def main() -> None:
    """Application entry point."""

    try:
        asyncio.run(run_worker())

    except KeyboardInterrupt:
        logger.info("Worker interrupted by keyboard")

    except Exception:
        logger.exception("Document worker failed")
        raise


if __name__ == "__main__":
    main()
