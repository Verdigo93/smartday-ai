"""Worker entry point (reminders, digests, demo cleanup): ``python -m smartday.worker``."""

from __future__ import annotations

import asyncio
import signal

from smartday.bot.app import make_bot
from smartday.config import get_settings
from smartday.db.session import make_engine, make_sessionmaker
from smartday.logging_setup import setup_logging
from smartday.worker.runner import Worker


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN is not set. Copy .env.example to .env and fill it in.")
    engine = make_engine(settings.database_url)
    bot = make_bot(settings.bot_token)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    # `docker compose stop` sends SIGTERM. The process is PID 1 in the container, where a signal without a
    # handler is ignored, so without this the worker was killed after the 10 s grace period.
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows: Ctrl+C still stops the process via KeyboardInterrupt
            pass
    try:
        await Worker(make_sessionmaker(engine), bot, settings).run_forever(stop)
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
