"""Middlewares: anti-spam, friendly error replies, DB session + current user."""

from __future__ import annotations

import datetime as dt
import logging
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.client.session.middlewares.base import BaseRequestMiddleware, NextRequestMiddlewareType
from aiogram.methods import TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import CallbackQuery, Message, TelegramObject, Update
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.bot.fsm_storage import current_session
from smartday.db.models import Reminder
from smartday.i18n import Translator, t
from smartday.services import metrics
from smartday.services import users as user_service
from smartday.services.errors import DomainError

log = logging.getLogger(__name__)
Handler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]


def _from_user(event: TelegramObject) -> Any:
    if isinstance(event, Update):
        inner = event.event
        return getattr(inner, "from_user", None)
    return getattr(event, "from_user", None)


class RateLimitMiddleware(BaseMiddleware):
    """Sliding window per user. Over the limit: one warning, then silence."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self.clock = clock
        self.hits: dict[int, deque[float]] = defaultdict(deque)
        self.warned: dict[int, float] = {}

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        user = _from_user(event)
        if user is None:
            return await handler(event, data)
        now = self.clock()
        q = self.hits[user.id]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            if now - self.warned.get(user.id, -1e9) > 60:
                self.warned[user.id] = now
                msg = t(user_service.pick_language(user.language_code), "err.slow_down")
                inner = event.event if isinstance(event, Update) else event
                if isinstance(inner, Message):
                    await inner.answer(msg)
                elif isinstance(inner, CallbackQuery):
                    await inner.answer(msg, show_alert=True)
            return None
        q.append(now)
        if len(self.hits) > 50_000:
            self.hits = defaultdict(deque, {k: v for k, v in self.hits.items() if v and now - v[-1] < 60})
        return await handler(event, data)


def event_place(event: TelegramObject) -> str:
    """Where an error happened, without any user text: command name or callback prefix."""
    inner = event.event if isinstance(event, Update) else event
    if isinstance(inner, CallbackQuery):
        prefix = (inner.data or "").split(":", 2)
        return "button:" + ":".join(p for p in prefix[:2] if p.isascii() and p.replace("_", "").isalnum())
    if isinstance(inner, Message):
        if inner.voice:
            return "message:voice"
        text = inner.text or ""
        if text.startswith("/"):
            cmd = text[1:].split()[0].split("@")[0] if len(text) > 1 else ""
            return "command:" + (cmd[:24] if cmd.isascii() and cmd.replace("_", "").isalnum() else "?")
        return "message:text" if text else "message:other"
    return type(inner).__name__


class ErrorReplyMiddleware(BaseMiddleware):
    """Users see a clear message, never a crash. Logs contain no message text.

    Unexpected errors are also stored (class name + place only) for the admin panel.
    """

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession] | None = None) -> None:
        self.sessionmaker = sessionmaker

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        try:
            return await handler(event, data)
        except DomainError as e:
            await self._reply(event, data, t(self._lang(event, data), e.key, **e.params))
        except Exception as e:
            log.exception("unhandled error in handler (%s)", type(e).__name__)
            await self._record(type(e).__name__, event_place(event))
            await self._reply(event, data, t(self._lang(event, data), "err.generic"))
        return None

    async def _record(self, kind: str, place: str) -> None:
        if self.sessionmaker is None:
            return
        try:
            async with self.sessionmaker() as session, session.begin():
                await metrics.record_error(session, "bot", kind, place)
        except Exception:
            log.warning("could not record the error event")

    @staticmethod
    def _lang(event: TelegramObject, data: dict[str, Any]) -> str:
        if "lang" in data:
            return str(data["lang"])
        user = _from_user(event)
        return user_service.pick_language(getattr(user, "language_code", None))

    @staticmethod
    async def _reply(event: TelegramObject, data: dict[str, Any], text: str) -> None:
        inner = event.event if isinstance(event, Update) else event
        try:
            if isinstance(inner, CallbackQuery):
                await inner.answer(text[:200], show_alert=True)
            elif isinstance(inner, Message):
                await inner.answer(text)
        except Exception:
            log.warning("could not deliver error message")


class DbSessionMiddleware(BaseMiddleware):
    """Opens a session per update, loads/creates the user, commits on success."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self.sessionmaker = sessionmaker

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        tg_user = _from_user(event)
        async with self.sessionmaker() as session:
            token = current_session.set(session)
            data["session"] = session
            if tg_user is not None and not tg_user.is_bot:
                user, created = await user_service.get_or_create(session, tg_user.id, tg_user.language_code)
                now = dt.datetime.now(dt.UTC)
                user_service.touch(user, now)
                if user.is_blocked:  # the user is back: resume paused reminders
                    user.is_blocked = False
                    await session.execute(
                        update(Reminder)
                        .where(Reminder.user_id == user.id, Reminder.status == "paused")
                        .values(status="active", locked_until=None, send_attempts=0)
                    )
                data["user"] = user
                data["user_created"] = created
                data["lang"] = user.language
                data["tr"] = Translator(user.language)
            try:
                result = await handler(event, data)
            except BaseException:
                await session.rollback()
                raise
            finally:
                current_session.reset(token)
            await session.commit()
            return result


class CommitBeforeSend(BaseRequestMiddleware):
    """Commit the update's transaction before every call to the Telegram API.

    A Telegram round trip takes 50-150 ms. Without this the handler would hold its database connection
    (and row locks) for that whole time, so the connection pool, not the CPU, would limit how many users
    the bot serves at once (found by the stage 5 load test). It is also the honest order: the user is told
    "saved" only after the data really is saved. Work after the call continues in a new transaction.
    """

    async def __call__(
        self, make_request: NextRequestMiddlewareType[TelegramType], bot: Bot, method: TelegramMethod[TelegramType],
    ) -> Any:
        session = current_session.get()
        if session is not None and session.in_transaction():
            await session.commit()
        return await make_request(bot, method)


def install_request_middlewares(bot: Bot) -> Bot:
    bot.session.middleware(CommitBeforeSend())
    return bot
