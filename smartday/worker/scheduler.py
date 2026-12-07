"""Database-backed reminder scheduler.

Algorithm (one tick, every ``worker_interval_seconds``):

1. **Claim** - in a short transaction select due reminders
   (``status='active' AND next_run_at <= now`` and no live lease) with
   ``FOR UPDATE SKIP LOCKED`` and set ``locked_until = now + lease``.
   Two workers can never claim the same row.
2. **Deliver** - send each claimed reminder outside any transaction,
   respecting Telegram rate limits (see ``sender.py``).
3. **Finalise** - one-off reminders become ``fired``; recurring ones get the
   next ``next_run_at`` computed from their RRULE; the lease is cleared.

Restart safety: everything lives in the database. If the process dies after
claiming, the lease expires and the reminder is picked up again. If it dies in
the tiny window between a successful send and step 3, that one reminder may be
sent twice - we deliberately prefer "at least once" over losing a reminder.

Quiet hours: a reminder due inside the user's quiet period is not sent; its
``next_run_at`` is moved to the end of the quiet period.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from aiogram import Bot
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.bot import keyboards
from smartday.config import Settings
from smartday.db.models import Reminder, User
from smartday.i18n import Translator, esc
from smartday.parsing.recurrence import to_local, to_utc
from smartday.services import metrics
from smartday.services.reminders import compute_next
from smartday.services.users import in_quiet_hours, quiet_end_after
from smartday.worker.sender import RateLimiter, SendResult, deliver

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


@dataclass
class TickStats:
    claimed: int = 0
    sent: int = 0
    postponed: int = 0
    blocked: int = 0
    failed: int = 0
    max_delay_s: float = 0.0
    errors: list[str] = field(default_factory=list)


def render(rem: Reminder, user: User) -> tuple[str, object]:
    tr = Translator(user.language)
    text = f"⏰ <b>{esc(rem.text)}</b>"
    if rem.rrule:
        text += f"\n<i>🔁 {esc(tr.rule(rem.rrule))}</i>"
    return text, keyboards.reminder_fired(tr, rem.id)


class ReminderScheduler:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        bot: Bot,
        settings: Settings,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.bot = bot
        self.settings = settings
        self.sleep = sleep or asyncio.sleep
        self.limiter = RateLimiter(settings.send_global_per_second, settings.send_per_chat_interval, sleep=self.sleep)
        self.last_tick: dt.datetime | None = None
        self.last_stats = TickStats()

    async def claim(self, now: dt.datetime) -> list[int]:
        lease = dt.timedelta(seconds=self.settings.worker_lease_seconds)
        async with self.sessionmaker() as session, session.begin():
            q = (
                select(Reminder.id)
                .where(
                    Reminder.status == "active",
                    Reminder.next_run_at <= now,
                    or_(Reminder.locked_until.is_(None), Reminder.locked_until < now),
                )
                .order_by(Reminder.next_run_at)
                .limit(self.settings.worker_batch_size)
                .with_for_update(skip_locked=True)
            )
            ids = list((await session.execute(q)).scalars())
            if ids:
                await session.execute(
                    update(Reminder)
                    .where(Reminder.id.in_(ids))
                    .values(locked_until=now + lease, send_attempts=Reminder.send_attempts + 1)
                )
        return ids

    async def process(self, rem_id: int, now: dt.datetime, stats: TickStats) -> None:
        async with self.sessionmaker() as session, session.begin():
            rem = await session.get(Reminder, rem_id)
            if rem is None or rem.status != "active" or rem.locked_until is None:
                return
            user = await session.get(User, rem.user_id)
            if user is None:
                return
            if user.is_blocked:
                rem.status, rem.locked_until = "paused", None
                return
            local = to_local(now, user.timezone)
            if in_quiet_hours(user, local):
                rem.next_run_at = to_utc(quiet_end_after(user, local), user.timezone)
                rem.locked_until, rem.send_attempts = None, 0
                stats.postponed += 1
                return
            stats.max_delay_s = max(stats.max_delay_s, (now - rem.next_run_at).total_seconds())
            text, markup = render(rem, user)
            chat_id = user.id

        result = await deliver(
            lambda: self.bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML"),  # type: ignore[arg-type]
            self.limiter,
            chat_id,
            sleep=self.sleep,
        )

        async with self.sessionmaker() as session, session.begin():
            rem = await session.get(Reminder, rem_id)
            user = await session.get(User, chat_id)
            if rem is None or user is None:
                return
            if result is SendResult.OK:
                stats.sent += 1
                await metrics.incr(session, metrics.REMINDER_SENT, now=now)
                rem.last_sent_at = now
                rem.send_attempts = 0
                rem.locked_until = None
                nxt = compute_next(rem, user.timezone, now)
                if rem.rrule is None:
                    rem.status = "fired"
                elif nxt is None:
                    rem.status = "done"
                else:
                    rem.next_run_at = nxt
            elif result is SendResult.BLOCKED:
                stats.blocked += 1
                user.is_blocked = True
                rem.status, rem.locked_until = "paused", None
            else:
                stats.failed += 1
                if rem.send_attempts >= MAX_ATTEMPTS:
                    rem.status, rem.locked_until = "paused", None
                    stats.errors.append(f"reminder {rem_id}: gave up after {MAX_ATTEMPTS} attempts")
                    await metrics.record_error(session, "worker", "ReminderGaveUp", "reminder:send")
                # otherwise keep the lease: it expires and the reminder is retried

    async def tick(self, now: dt.datetime | None = None) -> TickStats:
        now = now or dt.datetime.now(dt.UTC)
        stats = TickStats()
        ids = await self.claim(now)
        stats.claimed = len(ids)
        # Send in parallel: each message waits ~0.1 s for Telegram, so one-by-one sending could not reach
        # the allowed 25 msg/s. The shared rate limiter still enforces the limits.
        gate = asyncio.Semaphore(max(1, self.settings.worker_send_concurrency))

        async def one(rid: int) -> None:
            async with gate:
                try:
                    await self.process(rid, now, stats)
                except Exception as e:  # never let one bad row stop the queue
                    log.exception("failed to process reminder %s", rid)
                    stats.errors.append(f"reminder {rid}: {type(e).__name__}")
                    async with self.sessionmaker() as session, session.begin():
                        await metrics.record_error(session, "worker", type(e).__name__, "reminder:process")

        await asyncio.gather(*(one(rid) for rid in ids))
        self.last_tick, self.last_stats = now, stats
        if stats.claimed:
            log.info(
                "tick: claimed=%d sent=%d postponed=%d blocked=%d failed=%d max_delay=%.0fs",
                stats.claimed, stats.sent, stats.postponed, stats.blocked, stats.failed, stats.max_delay_s,
            )
        return stats

    async def run_forever(self) -> None:
        log.info("reminder worker started, interval=%ss", self.settings.worker_interval_seconds)
        while True:
            try:
                stats = await self.tick()
                # keep draining if a full batch was claimed
                if stats.claimed >= self.settings.worker_batch_size:
                    continue
            except Exception:
                log.exception("worker tick failed")
            await asyncio.sleep(self.settings.worker_interval_seconds)
