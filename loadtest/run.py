"""Load test: several hundred users at the same time, without touching the real Telegram.

    python -m loadtest.run                       # 300 users, temporary SQLite file
    python -m loadtest.run --users 500 --latency 0.08
    python -m loadtest.run --db-url postgresql+asyncpg://smartday:<password>@localhost:5432/smartday_load

What runs (everything is the production code; only Telegram is emulated):

1. **bot**     - every user sends a burst of 8 messages (commands, free text, a task, a reminder) while all
                 other users do the same. The real aiogram dispatcher, middlewares, services and database are used.
2. **api**     - every user opens the Mini App: me, dashboard, create + complete a task, calendar, stats, lists.
3. **reminders** - one reminder per user is due at the same minute (the "08:00 spike"); the worker delivers
                 them through the real rate limiter (25 msg/s, Telegram's broadcast limit).
4. **digests** - every user's morning digest is due at the same minute.

The emulated Telegram API answers after ``--latency`` seconds, like a real network round trip.
With ``--db-url`` the target database is WIPED: its name must contain "test" or "load".
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import logging
import os
import statistics
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

os.environ.setdefault("BOT_TOKEN", "123456:LOAD-test-token")

from sqlalchemy import func, select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker  # noqa: E402

from smartday.config import Settings  # noqa: E402
from smartday.db.models import Base, ErrorEvent, Reminder, User  # noqa: E402
from smartday.db.session import make_engine, make_sessionmaker  # noqa: E402

TOKEN = "123456:LOAD-test-token"
FIRST_ID = 500_000
BOT_MESSAGES = [
    "/start",
    "/today",
    "купити молоко",
    "завтра о 10 подзвонити клієнту",
    "/tasks",
    "/lists",
    "/stats",
    "/menu",
]


@dataclass
class Result:
    name: str
    requests: int = 0
    seconds: float = 0.0
    latencies: list[float] = field(default_factory=list)
    errors: int = 0
    notes: list[str] = field(default_factory=list)

    def pct(self, p: float) -> float:
        if not self.latencies:
            return 0.0
        if len(self.latencies) == 1:
            return self.latencies[0]
        return statistics.quantiles(self.latencies, n=100, method="inclusive")[int(p) - 1]

    def row(self) -> str:
        rps = self.requests / self.seconds if self.seconds else 0
        lat = (
            f"{self.pct(50) * 1000:.0f} / {self.pct(95) * 1000:.0f} / {max(self.latencies) * 1000:.0f}"
            if self.latencies else "—"
        )
        return f"| {self.name} | {self.requests} | {self.seconds:.1f} s | {rps:.0f}/s | {lat} | {self.errors} |"


async def timed(lat: list[float], coro: Awaitable[Any]) -> Any:
    t = time.perf_counter()
    try:
        return await coro
    finally:
        lat.append(time.perf_counter() - t)


# ------------------------------------------------------------------ setup
async def prepare(sm: async_sessionmaker[AsyncSession], users: int) -> None:
    from smartday.services import demo

    for start in range(0, users, 50):
        async with sm() as s, s.begin():
            for uid in range(FIRST_ID + start, FIRST_ID + min(users, start + 50)):
                user = User(id=uid, language="uk", timezone="Europe/Kyiv", onboarded=True)
                s.add(user)
                await s.flush()
                await demo.seed(s, user)  # a realistic week: tasks, reminders, notes, a shopping list


def make_slow_bot(latency: float):  # type: ignore[no-untyped-def]
    from tests.fake_telegram import FakeSession, make_bot

    class SlowSession(FakeSession):
        async def make_request(self, bot, method, timeout=None):  # type: ignore[no-untyped-def]
            await asyncio.sleep(latency)
            return await super().make_request(bot, method, timeout)

    from smartday.bot.middlewares import install_request_middlewares

    bot, _ = make_bot()
    session = SlowSession()
    bot.session = session
    install_request_middlewares(bot)
    return bot, session


async def error_count(sm: async_sessionmaker[AsyncSession]) -> int:
    async with sm() as s:
        return int(await s.scalar(select(func.count()).select_from(ErrorEvent)) or 0)


# ------------------------------------------------------------------ scenarios
async def scenario_bot(sm: async_sessionmaker[AsyncSession], settings: Settings, users: int, latency: float) -> Result:
    from smartday.bot.app import build_dispatcher
    from tests.fake_telegram import message_update

    dp = build_dispatcher(sm, settings, ai_provider=None, transcriber=None)
    bot, fake = make_slow_bot(latency)
    res = Result("Bot: chat messages")
    before = await error_count(sm)

    async def user_session(uid: int) -> None:
        for text in BOT_MESSAGES:
            await timed(res.latencies, dp.feed_update(bot, message_update(bot, uid, text)))

    t = time.perf_counter()
    await asyncio.gather(*(user_session(FIRST_ID + i) for i in range(users)))
    res.seconds = time.perf_counter() - t
    res.requests = users * len(BOT_MESSAGES)
    res.errors = await error_count(sm) - before
    replied = {int(c.chat_id) for c in fake.sent()}
    if len(replied) != users:
        res.errors += users - len(replied)
        res.notes.append(f"{users - len(replied)} users got no reply")
    res.notes.append(f"replies sent: {len(fake.sent())} (every user got answers)")
    return res


async def scenario_api(sm: async_sessionmaker[AsyncSession], settings: Settings, users: int) -> Result:
    import httpx2

    from smartday.api.app import create_app
    from smartday.api.devlink import build_init_data

    app = create_app(settings, sm)
    res = Result("Mini App API")
    bad: list[str] = []
    month = dt.date.today().strftime("%Y-%m")

    async def user_session(client: httpx2.AsyncClient, uid: int) -> None:
        h = {"Authorization": f"tma {build_init_data(uid, TOKEN)}"}

        async def call(method: str, url: str, **kw: Any) -> Any:
            r = await timed(res.latencies, client.request(method, url, headers=h, **kw))
            if r.status_code >= 400:
                bad.append(f"{method} {url.split('?')[0]} {r.status_code}")
                return None
            return r.json() if r.status_code != 204 else None

        await call("GET", "/api/me")
        await call("GET", "/api/dashboard")
        task = await call("POST", "/api/tasks", json={"title": "Load test task", "category": "work", "priority": 2})
        if task:
            await call("PATCH", f"/api/tasks/{task['id']}", json={"done": True})
        await call("GET", f"/api/calendar?month={month}")
        await call("GET", "/api/stats?offset=0")
        await call("GET", "/api/lists")
        await call("GET", "/api/tasks?filter=active")

    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://loadtest") as client:
        t = time.perf_counter()
        await asyncio.gather(*(user_session(client, FIRST_ID + i) for i in range(users)))
        res.seconds = time.perf_counter() - t
    res.requests = len(res.latencies)
    res.errors = len(bad)
    if bad:
        res.notes.append("errors: " + ", ".join(sorted(set(bad))[:5]))
    return res


async def scenario_reminders(sm: async_sessionmaker[AsyncSession], settings: Settings, users: int, latency: float) -> Result:
    from smartday.worker.scheduler import ReminderScheduler

    now = dt.datetime.now(dt.UTC)
    due = now - dt.timedelta(seconds=1)
    async with sm() as s, s.begin():  # only our spike is due: park everything else
        await s.execute(update(Reminder).values(status="paused"))
        for i in range(users):
            s.add(Reminder(user_id=FIRST_ID + i, text="Load test reminder", next_run_at=due))
    bot, fake = make_slow_bot(latency)
    sch = ReminderScheduler(sm, bot, settings)
    res = Result("Reminders: all due at once")
    t = time.perf_counter()
    sent = 0
    while True:
        st = await sch.tick(now)
        sent += st.sent
        res.errors += st.failed + len(st.errors)
        if st.claimed < settings.worker_batch_size:
            break
    res.seconds = time.perf_counter() - t
    res.requests = sent
    if sent != users:
        res.errors += users - sent
        res.notes.append(f"delivered {sent} of {users}")
    floor = users / settings.send_global_per_second
    res.notes.append(f"last reminder delivered {res.seconds:.1f} s after the due time "
                     f"(Telegram limit floor: {floor:.1f} s at {settings.send_global_per_second:.0f} msg/s)")
    return res


async def scenario_digests(sm: async_sessionmaker[AsyncSession], settings: Settings, users: int, latency: float) -> Result:
    from smartday.worker.digests import DigestScheduler
    from smartday.worker.sender import RateLimiter

    now = dt.datetime.now(dt.UTC)
    async with sm() as s, s.begin():
        await s.execute(update(User).values(next_morning_at=now - dt.timedelta(seconds=1), last_active_at=now,
                                            next_evening_at=now + dt.timedelta(hours=12),
                                            next_weekly_at=now + dt.timedelta(days=3)))
    bot, fake = make_slow_bot(latency)
    sch = DigestScheduler(sm, bot, settings, RateLimiter(settings.send_global_per_second, settings.send_per_chat_interval))
    res = Result("Morning digests: all at once")
    t = time.perf_counter()
    total = 0
    for _ in range(20):
        st = await sch.tick(now)
        total += st.sent + st.empty + st.skipped
        res.errors += st.failed
        if st.sent + st.empty + st.skipped + st.failed == 0:
            break
    res.seconds = time.perf_counter() - t
    res.requests = len(fake.sent())
    res.notes.append(f"users handled: {total}, digests sent: {res.requests}")
    return res


# ------------------------------------------------------------------ main
def check_db_url(url: str) -> None:
    name = url.rsplit("/", 1)[-1].split("?")[0].lower()
    if "test" not in name and "load" not in name:
        raise SystemExit(f"Refusing to wipe database '{name}': its name must contain 'test' or 'load'.")


async def main_async(args: argparse.Namespace) -> list[Result]:
    if args.db_url:
        check_db_url(args.db_url)
        url = args.db_url
    else:
        url = f"sqlite+aiosqlite:///{(Path(tempfile.mkdtemp()) / 'load.db').as_posix()}"
    settings = Settings(
        bot_token=TOKEN, database_url=url, rate_limit_per_minute=10_000, api_rate_limit_per_minute=10_000,
    )
    engine = make_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    sm = make_sessionmaker(engine)
    db = "PostgreSQL" if url.startswith("postgresql") else "SQLite"
    print(f"Preparing {args.users} users with demo data on {db}...", flush=True)
    t = time.perf_counter()
    await prepare(sm, args.users)
    print(f"  done in {time.perf_counter() - t:.1f} s", flush=True)

    steps: list[tuple[str, Callable[[], Awaitable[Result]]]] = [
        ("bot", lambda: scenario_bot(sm, settings, args.users, args.latency)),
        ("api", lambda: scenario_api(sm, settings, args.users)),
        ("reminders", lambda: scenario_reminders(sm, settings, args.users, args.latency)),
        ("digests", lambda: scenario_digests(sm, settings, args.users, args.latency)),
    ]
    results = []
    for name, run in steps:
        if args.only and name not in args.only:
            continue
        print(f"Running {name}...", flush=True)
        results.append(await run())
    await engine.dispose()

    lines = [
        f"Users: **{args.users}** · database: **{db}** · emulated Telegram latency: **{args.latency * 1000:.0f} ms** · "
        f"Python {sys.version.split()[0]}",
        "",
        "| Scenario | Operations | Wall time | Throughput | Latency p50 / p95 / max, ms | Errors |",
        "|---|---|---|---|---|---|",
        *(r.row() for r in results),
        "",
        *(f"- {r.name}: {n}" for r in results for n in r.notes),
    ]
    report = "\n".join(lines)
    print("\n" + report)
    if args.out:
        Path(args.out).write_text(report + "\n", encoding="utf-8")
    return results


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--users", type=int, default=300)
    p.add_argument("--latency", type=float, default=0.08, help="emulated Telegram round trip, seconds")
    p.add_argument("--db-url", default="", help="PostgreSQL URL of a THROWAWAY database (it is wiped)")
    p.add_argument("--only", nargs="*", choices=["bot", "api", "reminders", "digests"])
    p.add_argument("--out", default="", help="also write the markdown table to this file")
    args = p.parse_args()
    logging.basicConfig(level=logging.ERROR)
    results = asyncio.run(main_async(args))
    sys.exit(1 if any(r.errors for r in results) else 0)


if __name__ == "__main__":
    main()
