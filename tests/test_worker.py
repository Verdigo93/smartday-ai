"""Reminder worker: delivery, no duplicates, restart recovery, quiet hours, Telegram errors."""

from __future__ import annotations

import asyncio
import datetime as dt

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import SendMessage
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.config import Settings
from smartday.db.models import Reminder, User
from smartday.parsing.recurrence import RuleSpec, build_rule, to_local
from smartday.worker import sender
from smartday.worker.scheduler import ReminderScheduler
from tests.conftest import create_user
from tests.fake_telegram import find_button, make_bot

T0 = dt.datetime(2026, 12, 7, 8, 0, tzinfo=dt.UTC)  # 10:00 in Kyiv


async def no_sleep(_s: float) -> None:
    return None


def Scheduler(sm, bot, settings):  # type: ignore[no-untyped-def]  # noqa: N802
    """Scheduler whose retry/back-off pauses are instant in tests."""
    return ReminderScheduler(sm, bot, settings, sleep=no_sleep)


async def add_reminder(sm: async_sessionmaker[AsyncSession], user_id: int = 1, *, at: dt.datetime = T0, rrule: str | None = None,
                       tz: str = "Europe/Kyiv", quiet: tuple[dt.time, dt.time] | None = None) -> int:
    async with sm() as s, s.begin():
        if await s.get(User, user_id) is None:
            u = await create_user(s, user_id, tz=tz)
            if quiet:
                u.quiet_start, u.quiet_end = quiet
        rem = Reminder(user_id=user_id, text=f"Reminder for {user_id}", rrule=rrule, next_run_at=at)
        s.add(rem)
        await s.flush()
        return rem.id


async def get_rem(sm: async_sessionmaker[AsyncSession], rid: int) -> Reminder:
    async with sm() as s:
        rem = await s.get(Reminder, rid)
        assert rem is not None
        return rem


async def test_due_reminder_is_sent_once_with_buttons(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    rid = await add_reminder(sessionmaker)
    bot, fake = make_bot()
    sch = Scheduler(sessionmaker, bot, settings)

    assert (await sch.tick(T0 - dt.timedelta(minutes=1))).claimed == 0  # not due yet
    stats = await sch.tick(T0 + dt.timedelta(seconds=5))
    assert stats.sent == 1
    msg = fake.sent()[0]
    assert msg.chat_id == 1 and "Reminder for 1" in msg.text
    for label in ("Готово", "+15", "+1", "Завтра"):
        find_button(msg.reply_markup, label)
    assert (await get_rem(sessionmaker, rid)).status == "fired"

    # following ticks and a "restarted" worker never resend it
    await sch.tick(T0 + dt.timedelta(minutes=1))
    await Scheduler(sessionmaker, bot, settings).tick(T0 + dt.timedelta(minutes=5))
    assert len(fake.sent()) == 1


async def test_crash_after_claim_is_recovered_after_lease(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    rid = await add_reminder(sessionmaker)
    bot, fake = make_bot()
    crashed = Scheduler(sessionmaker, bot, settings)
    assert await crashed.claim(T0) == [rid]  # worker dies right after claiming

    fresh = Scheduler(sessionmaker, bot, settings)
    assert (await fresh.tick(T0 + dt.timedelta(seconds=30))).claimed == 0  # lease still held
    stats = await fresh.tick(T0 + dt.timedelta(seconds=settings.worker_lease_seconds + 1))
    assert stats.sent == 1
    assert len(fake.sent()) == 1


async def test_two_workers_do_not_duplicate(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    for uid in range(1, 21):
        await add_reminder(sessionmaker, uid)
    bot, fake = make_bot()
    w1, w2 = Scheduler(sessionmaker, bot, settings), Scheduler(sessionmaker, bot, settings)
    await asyncio.gather(w1.tick(T0), w2.tick(T0))
    chats = [int(m.chat_id) for m in fake.sent()]
    assert sorted(chats) == list(range(1, 21))  # every user exactly once


async def test_recurring_reminder_advances(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    rule = build_rule(RuleSpec("DAILY"), dt.datetime(2026, 12, 7, 10))
    rid = await add_reminder(sessionmaker, rrule=rule)
    bot, fake = make_bot()
    sch = Scheduler(sessionmaker, bot, settings)
    await sch.tick(T0)
    rem = await get_rem(sessionmaker, rid)
    assert rem.status == "active"
    assert to_local(rem.next_run_at, "Europe/Kyiv") == dt.datetime(2026, 12, 8, 10)
    assert "🔁" in fake.sent()[0].text


async def test_recurring_after_long_downtime_sends_once(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    rule = build_rule(RuleSpec("DAILY"), dt.datetime(2026, 12, 1, 10))
    rid = await add_reminder(sessionmaker, rrule=rule, at=dt.datetime(2026, 12, 1, 8, tzinfo=dt.UTC))
    bot, fake = make_bot()
    sch = Scheduler(sessionmaker, bot, settings)
    await sch.tick(T0 + dt.timedelta(hours=1))  # 6 days later
    await sch.tick(T0 + dt.timedelta(hours=1, minutes=1))
    assert len(fake.sent()) == 1
    assert to_local((await get_rem(sessionmaker, rid)).next_run_at, "Europe/Kyiv") == dt.datetime(2026, 12, 8, 10)


async def test_quiet_hours_postpone(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    at = dt.datetime(2026, 12, 7, 21, 30, tzinfo=dt.UTC)  # 23:30 in Kyiv
    rid = await add_reminder(sessionmaker, at=at, quiet=(dt.time(22), dt.time(7)))
    bot, fake = make_bot()
    sch = Scheduler(sessionmaker, bot, settings)
    stats = await sch.tick(at)
    assert stats.postponed == 1 and not fake.sent()
    rem = await get_rem(sessionmaker, rid)
    assert to_local(rem.next_run_at, "Europe/Kyiv") == dt.datetime(2026, 12, 8, 7, 0)
    await sch.tick(rem.next_run_at)
    assert len(fake.sent()) == 1


async def test_blocked_user_pauses_reminders(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    rid = await add_reminder(sessionmaker)
    bot, fake = make_bot()
    fake.fail_queue.append(TelegramForbiddenError(method=SendMessage(chat_id=1, text="x"), message="bot was blocked by the user"))
    stats = await Scheduler(sessionmaker, bot, settings).tick(T0)
    assert stats.blocked == 1
    assert (await get_rem(sessionmaker, rid)).status == "paused"
    async with sessionmaker() as s:
        assert (await s.get(User, 1)).is_blocked  # type: ignore[union-attr]


async def test_retry_after_and_network_errors_are_retried(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    await add_reminder(sessionmaker)
    bot, fake = make_bot()
    m = SendMessage(chat_id=1, text="x")
    fake.fail_queue += [TelegramRetryAfter(method=m, message="flood", retry_after=3), TelegramNetworkError(method=m, message="timeout")]
    stats = await Scheduler(sessionmaker, bot, settings).tick(T0)
    assert stats.sent == 1 and len(fake.sent()) == 1


async def test_persistent_failure_retries_later_then_gives_up(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    rid = await add_reminder(sessionmaker)
    bot, fake = make_bot()
    m = SendMessage(chat_id=1, text="x")
    sch = Scheduler(sessionmaker, bot, settings)
    t = T0
    for _ in range(5):
        fake.fail_queue += [TelegramNetworkError(method=m, message="down")] * 4
        await sch.tick(t)
        t += dt.timedelta(seconds=settings.worker_lease_seconds + 1)
    assert (await get_rem(sessionmaker, rid)).status == "paused"
    assert not fake.sent()


async def test_rate_limiter_spacing() -> None:
    clock = [0.0]
    limiter = sender.RateLimiter(per_second=10, per_chat_interval=1.0, clock=lambda: clock[0])
    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)

    limiter._sleep = fake_sleep  # noqa: SLF001
    await limiter.wait(1)
    await limiter.wait(2)  # other chat: only global spacing (0.1s)
    await limiter.wait(1)  # same chat: must wait ~1s
    assert slept[0] == pytest.approx(0.1)
    assert slept[1] == pytest.approx(1.0)


async def test_deleted_reminder_between_claim_and_send_is_skipped(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    rid = await add_reminder(sessionmaker)
    bot, fake = make_bot()
    sch = Scheduler(sessionmaker, bot, settings)
    await sch.claim(T0)
    async with sessionmaker() as s, s.begin():
        await s.delete(await s.get(Reminder, rid))
    await sch.tick(T0 + dt.timedelta(seconds=settings.worker_lease_seconds + 1))
    assert not fake.sent()
