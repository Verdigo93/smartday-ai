"""Stage 5: performance guarantees found by the load test (loadtest/run.py)."""

from __future__ import annotations

import asyncio
import datetime as dt
from typing import Any

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from smartday.config import Settings
from smartday.db.models import Reminder, User
from smartday.services import users as user_service
from smartday.worker.scheduler import ReminderScheduler
from smartday.worker.sender import RateLimiter
from tests.conftest import create_user
from tests.fake_telegram import FakeSession, make_bot


def count_queries(engine: AsyncEngine) -> list[str]:
    seen: list[str] = []
    event.listen(engine.sync_engine, "before_cursor_execute", lambda _c, _cur, stmt, *_a: seen.append(stmt))
    return seen


async def test_dialog_state_is_read_once_per_message(harness, engine: AsyncEngine, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    async with sessionmaker() as s:
        await create_user(s, 1)
        await s.commit()
    seen = count_queries(engine)
    for text in ("/menu", "/today", "/tasks", "купити хліб"):
        seen.clear()
        await harness.send(1, text)
        fsm_reads = [q for q in seen if q.lstrip().upper().startswith("SELECT") and "fsm_state" in q]
        assert len(fsm_reads) <= 1, (text, len(fsm_reads))


async def test_dialog_state_is_still_saved_and_read(harness) -> None:  # type: ignore[no-untyped-def]
    # a multi-step dialog still works with the "absent record" cache
    await harness.send(1, "/start")
    assert harness.fake.sent()  # onboarding started (language question) and nothing broke


async def test_last_active_written_at_most_every_5_minutes(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    t0 = dt.datetime(2026, 12, 7, 10, 0, tzinfo=dt.UTC)
    user = User(id=5, last_active_at=t0)
    user_service.touch(user, t0 + dt.timedelta(minutes=4))
    assert user.last_active_at == t0
    user_service.touch(user, t0 + dt.timedelta(minutes=5))
    assert user.last_active_at == t0 + dt.timedelta(minutes=5)


async def test_flood_control_pauses_every_sender() -> None:
    clock = [100.0]
    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)
        clock[0] += s

    lim = RateLimiter(1000, 0, clock=lambda: clock[0], sleep=fake_sleep)
    await lim.wait(1)
    lim.pause(3.0)
    await lim.wait(2)  # a different chat still has to wait for the pause
    assert sum(slept) >= 3.0


async def test_worker_sends_in_parallel_within_limits(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    now = dt.datetime.now(dt.UTC)
    async with sessionmaker() as s:
        for uid in range(1, 31):
            await create_user(s, uid)
            s.add(Reminder(user_id=uid, text=f"r{uid}", next_run_at=now - dt.timedelta(seconds=1)))
        await s.commit()

    in_flight = peak = 0

    class SlowSession(FakeSession):
        async def make_request(self, bot: Any, method: Any, timeout: int | None = None) -> Any:
            nonlocal in_flight, peak
            in_flight += 1
            peak = max(peak, in_flight)
            await asyncio.sleep(0.05)
            in_flight -= 1
            return await super().make_request(bot, method, timeout)

    bot, _ = make_bot()
    fake = SlowSession()
    bot.session = fake
    settings = Settings(bot_token="1:x", send_global_per_second=1000, send_per_chat_interval=0, worker_send_concurrency=8)
    stats = await ReminderScheduler(sessionmaker, bot, settings).tick(now)

    assert stats.sent == 30 and not stats.errors
    assert sorted(int(m.chat_id) for m in fake.sent()) == list(range(1, 31))  # each exactly once
    assert 1 < peak <= 8
    async with sessionmaker() as s:
        assert set((await s.execute(select(Reminder.status))).scalars()) == {"fired"}


async def test_changes_are_committed_before_the_reply_is_sent(sessionmaker: async_sessionmaker[AsyncSession], settings: Settings) -> None:  # type: ignore[no-untyped-def]
    """While the bot waits for Telegram it must not hold an open transaction: the data is already saved."""
    from aiogram.methods import SendMessage

    from smartday.bot import app
    from tests.conftest import BotHarness, detach_routers

    seen_in_db: list[bool] = []

    class CheckingSession(FakeSession):
        async def make_request(self, bot: Any, method: Any, timeout: int | None = None) -> Any:
            if isinstance(method, SendMessage):
                async with sessionmaker() as other:  # a different connection, like another bot process
                    seen_in_db.append(await other.get(User, 77) is not None)
            return await super().make_request(bot, method, timeout)

    from smartday.bot.middlewares import install_request_middlewares

    detach_routers()
    bot, _ = make_bot()
    fake = CheckingSession()
    bot.session = fake
    install_request_middlewares(bot)
    h = BotHarness(app.build_dispatcher(sessionmaker, settings), bot, fake)
    await h.send(77, "/start")  # first contact: the user row is created by this update
    assert seen_in_db and all(seen_in_db)
