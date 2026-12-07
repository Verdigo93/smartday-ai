"""The worker process: reminders, digests, demo cleanup and a heartbeat.

Everything runs in one loop so that a single process (or several replicas -
all claims use ``FOR UPDATE SKIP LOCKED``) covers all background work.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections.abc import Awaitable, Callable

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.config import Settings
from smartday.services import admin, demo
from smartday.worker.digests import DigestScheduler
from smartday.worker.scheduler import ReminderScheduler

log = logging.getLogger(__name__)
PURGE_EVERY = dt.timedelta(minutes=10)


class Worker:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        bot: Bot,
        settings: Settings,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.settings = settings
        self.reminders = ReminderScheduler(sessionmaker, bot, settings, sleep=sleep)
        self.digests = DigestScheduler(sessionmaker, bot, settings, self.reminders.limiter)
        self.last_purge: dt.datetime | None = None
        self.purged_total = 0

    async def purge_demo(self, now: dt.datetime) -> int:
        if not self.settings.demo_mode or (self.last_purge and now - self.last_purge < PURGE_EVERY):
            return 0
        self.last_purge = now
        async with self.sessionmaker() as session, session.begin():
            n = await demo.purge_expired(session, self.settings.demo_ttl_hours, now)
        if n:
            log.info("demo cleanup: erased %d expired demo accounts", n)
        self.purged_total += n
        return n

    async def tick(self, now: dt.datetime | None = None) -> bool:
        """One pass. Returns True when the reminder batch was full (more work waiting)."""
        now = now or dt.datetime.now(dt.UTC)
        r = await self.reminders.tick(now)
        d = await self.digests.tick(now)
        await self.purge_demo(now)
        async with self.sessionmaker() as session, session.begin():
            await admin.write_heartbeat(session, admin.WORKER, now, {
                "interval_s": self.settings.worker_interval_seconds,
                "reminders_claimed": r.claimed,
                "reminders_sent": r.sent,
                "reminders_failed": r.failed,
                "max_delay_s": round(r.max_delay_s, 1),
                "digests_sent": d.sent,
                "digests_failed": d.failed,
                "demo_purged_total": self.purged_total,
            })
        return r.claimed >= self.settings.worker_batch_size

    async def run_forever(self, stop: asyncio.Event | None = None) -> None:
        """Loop until ``stop`` is set. A pass that has started is always finished first, so a shutdown never
        interrupts a reminder between "sent" and "marked as sent"."""
        stop = stop or asyncio.Event()
        log.info("worker started, interval=%ss, demo_mode=%s", self.settings.worker_interval_seconds,
                 self.settings.demo_mode)
        while not stop.is_set():
            try:
                if await self.tick():
                    continue  # keep draining a full batch
            except Exception:
                log.exception("worker tick failed")
            try:  # sleep until the next pass, but wake up at once on shutdown
                await asyncio.wait_for(stop.wait(), self.settings.worker_interval_seconds)
            except TimeoutError:
                pass
        log.info("worker stopped")
