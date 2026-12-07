"""Shared fixtures.

By default tests run on a temporary SQLite file. Set TEST_DATABASE_URL to a
PostgreSQL URL (e.g. the docker-compose database) to run the same suite there:

    TEST_DATABASE_URL=postgresql+asyncpg://smartday:smartday@localhost:5432/smartday_test pytest
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio

os.environ.setdefault("BOT_TOKEN", "123456:TEST-token-for-tests")
os.environ["UNDO_WINDOW_MINUTES"] = "60"

from aiogram import Dispatcher  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker  # noqa: E402

from smartday.config import Settings  # noqa: E402
from smartday.db.models import Base, User  # noqa: E402
from smartday.db.session import make_engine, make_sessionmaker  # noqa: E402
from tests.fake_telegram import FakeSession, make_bot  # noqa: E402


@pytest_asyncio.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    eng = make_engine(url)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest.fixture
def sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return make_sessionmaker(engine)


@pytest_asyncio.fixture
async def session(sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with sessionmaker() as s:
        yield s


async def create_user(session: AsyncSession, user_id: int, tz: str = "Europe/Kyiv", lang: str = "uk") -> User:
    user = User(id=user_id, language=lang, timezone=tz, onboarded=True)
    session.add(user)
    await session.flush()
    return user


@pytest.fixture(autouse=True)
def _ignore_local_env_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must not depend on the developer's own .env (bot token, WEBAPP_URL, admin ids...)."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)


@pytest.fixture
def settings() -> Settings:
    return Settings(bot_token="123456:TEST-token-for-tests", rate_limit_per_minute=1000, send_global_per_second=1000, send_per_chat_interval=0)


def detach_routers() -> None:
    """Module-level routers can only be attached to one dispatcher: detach before re-use."""
    from smartday.bot import app

    for m in app.HANDLER_MODULES:
        m.router._parent_router = None  # noqa: SLF001


@pytest.fixture
def bot_env(sessionmaker: async_sessionmaker[AsyncSession], settings: Settings):  # type: ignore[no-untyped-def]
    """A real Dispatcher wired to the fake Telegram session."""
    from smartday.bot import app

    detach_routers()
    dp: Dispatcher = app.build_dispatcher(sessionmaker, settings)
    bot, fake = make_bot()
    return dp, bot, fake


class BotHarness:
    def __init__(self, dp: Dispatcher, bot, fake: FakeSession) -> None:  # type: ignore[no-untyped-def]
        self.dp, self.bot, self.fake = dp, bot, fake

    async def send(self, user_id: int, text: str, **kw) -> None:  # type: ignore[no-untyped-def]
        from tests.fake_telegram import message_update

        await self.dp.feed_update(self.bot, message_update(self.bot, user_id, text, **kw))

    async def press(self, user_id: int, data: str, **kw) -> None:  # type: ignore[no-untyped-def]
        from tests.fake_telegram import callback_update

        await self.dp.feed_update(self.bot, callback_update(self.bot, user_id, data, **kw))


@pytest.fixture
def harness(bot_env) -> BotHarness:  # type: ignore[no-untyped-def]
    return BotHarness(*bot_env)
