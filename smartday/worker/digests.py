"""Digest delivery (morning plan, evening summary, weekly report).

One tick:

1. **Initialise** - users whose digest is on but has no ``next_*_at`` yet get one.
2. **Claim** - in one short transaction select users with a due digest
   (``FOR UPDATE SKIP LOCKED``) and move ``next_*_at`` to the next occurrence
   right away. Digests are therefore *at most once*: if the process dies while
   sending, that one digest is lost rather than sent twice (a missed summary
   is harmless, a duplicate is annoying).
3. **Send** - outside the transaction, with the shared rate limiter.

Skipped without sending: blocked or not yet onboarded users, users inactive for
14+ days, digests more than 3 hours late (worker downtime) and digests with no
content. Inside quiet hours a digest is postponed to the end of quiet hours.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from dataclasses import dataclass

from aiogram import Bot
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.bot.reports import render_digest
from smartday.config import Settings
from smartday.db.models import User
from smartday.parsing.recurrence import to_local, to_utc
from smartday.services import digests, metrics
from smartday.services.users import in_quiet_hours, quiet_end_after
from smartday.worker.sender import RateLimiter, SendResult, deliver

log = logging.getLogger(__name__)


@dataclass
class DigestStats:
    sent: int = 0
    empty: int = 0
    skipped: int = 0
    postponed: int = 0
    failed: int = 0


def _enabled(kind: str) -> object:
    if kind == "morning":
        return User.morning_at.is_not(None)
    if kind == "evening":
        return User.evening_at.is_not(None)
    return User.weekly_digest.is_(True)


class DigestScheduler:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        bot: Bot,
        settings: Settings,
        limiter: RateLimiter,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.bot = bot
        self.settings = settings
        self.limiter = limiter

    async def initialise(self, now: dt.datetime) -> int:
        conds = [and_(_enabled(k), getattr(User, digests.NEXT_FIELD[k]).is_(None)) for k in digests.KINDS]
        async with self.sessionmaker() as session, session.begin():
            q = select(User).where(or_(*conds)).limit(self.settings.worker_batch_size * 5)
            users = list((await session.execute(q.with_for_update(skip_locked=True))).scalars())
            for user in users:
                for kind in digests.KINDS:
                    attr = digests.NEXT_FIELD[kind]
                    if getattr(user, attr) is None:
                        setattr(user, attr, digests.next_fire(user, kind, now))
        return len(users)

    async def claim(self, now: dt.datetime, st: DigestStats) -> list[tuple[int, str]]:
        due: list[tuple[int, str]] = []
        async with self.sessionmaker() as session, session.begin():
            for kind in digests.KINDS:
                col = getattr(User, digests.NEXT_FIELD[kind])
                q = (
                    select(User)
                    .where(col <= now)
                    .order_by(col)
                    .limit(self.settings.worker_batch_size)
                    .with_for_update(skip_locked=True)
                )
                for user in (await session.execute(q)).scalars():
                    attr = digests.NEXT_FIELD[kind]
                    fire_at: dt.datetime = getattr(user, attr)
                    local = to_local(now, user.timezone)
                    if digests.local_time(user, kind) is None:
                        setattr(user, attr, None)  # turned off meanwhile
                    elif digests.is_dormant(user, now) or now - fire_at > digests.LATE_LIMIT:
                        setattr(user, attr, digests.next_fire(user, kind, now))
                        st.skipped += 1
                    elif in_quiet_hours(user, local):
                        setattr(user, attr, to_utc(quiet_end_after(user, local), user.timezone))
                        st.postponed += 1
                    else:
                        setattr(user, attr, digests.next_fire(user, kind, now))
                        due.append((user.id, kind))
        return due

    async def send(self, user_id: int, kind: str, now: dt.datetime, st: DigestStats) -> None:
        async with self.sessionmaker() as session:
            user = await session.get(User, user_id)
            if user is None:
                return
            screen = await render_digest(session, user, kind, now)
        if screen is None:
            st.empty += 1
            return
        text, markup = screen
        result = await deliver(
            lambda: self.bot.send_message(user_id, text, reply_markup=markup, parse_mode="HTML"),
            self.limiter,
            user_id,
        )
        async with self.sessionmaker() as session, session.begin():
            if result is SendResult.OK:
                st.sent += 1
                await metrics.incr(session, metrics.DIGEST_SENT, now=now)
            elif result is SendResult.BLOCKED:
                user = await session.get(User, user_id)
                if user is not None:
                    user.is_blocked = True
            else:
                st.failed += 1
                await metrics.record_error(session, "worker", "DigestSendFailed", f"digest:{kind}")

    async def tick(self, now: dt.datetime | None = None) -> DigestStats:
        now = now or dt.datetime.now(dt.UTC)
        st = DigestStats()
        await self.initialise(now)
        gate = asyncio.Semaphore(max(1, self.settings.worker_send_concurrency))

        async def one(user_id: int, kind: str) -> None:
            async with gate:
                try:
                    await self.send(user_id, kind, now, st)
                except Exception as e:  # one broken digest must not stop the others
                    log.exception("digest %s failed", kind)
                    st.failed += 1
                    async with self.sessionmaker() as session, session.begin():
                        await metrics.record_error(session, "worker", type(e).__name__, f"digest:{kind}")

        await asyncio.gather(*(one(uid, kind) for uid, kind in await self.claim(now, st)))
        if st.sent or st.failed:
            log.info("digests: sent=%d empty=%d skipped=%d postponed=%d failed=%d",
                     st.sent, st.empty, st.skipped, st.postponed, st.failed)
        return st
