"""Bot assembly and entry point: ``python -m smartday.bot``."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.bot.fsm_storage import DbStorage
from smartday.bot.handlers import calendar, common, lists, notes, quick, reminders, tasks
from smartday.bot.handlers import settings as settings_handlers
from smartday.bot.middlewares import DbSessionMiddleware, ErrorReplyMiddleware, RateLimitMiddleware
from smartday.config import Settings, get_settings
from smartday.db.session import make_engine, make_sessionmaker
from smartday.logging_setup import setup_logging

log = logging.getLogger(__name__)

COMMANDS = {
    "uk": [
        ("menu", "Головне меню"), ("today", "Мій день"), ("tasks", "Завдання"), ("reminders", "Нагадування"),
        ("lists", "Списки"), ("notes", "Нотатки"), ("settings", "Налаштування"), ("undo", "Скасувати останню дію"),
        ("help", "Довідка"),
    ],
    "en": [
        ("menu", "Main menu"), ("today", "My day"), ("tasks", "Tasks"), ("reminders", "Reminders"),
        ("lists", "Lists"), ("notes", "Notes"), ("settings", "Settings"), ("undo", "Undo last action"),
        ("help", "Help"),
    ],
}


def build_dispatcher(sessionmaker: async_sessionmaker[AsyncSession], settings: Settings) -> Dispatcher:
    dp = Dispatcher(storage=DbStorage(sessionmaker))
    dp.update.outer_middleware(RateLimitMiddleware(settings.rate_limit_per_minute))
    dp.update.outer_middleware(ErrorReplyMiddleware())
    dp.update.outer_middleware(DbSessionMiddleware(sessionmaker))
    # order matters: specific routers first, free-text catch-all last
    dp.include_routers(
        common.router, settings_handlers.router, tasks.router, reminders.router,
        calendar.router, lists.router, notes.router, quick.router,
    )
    return dp


def make_bot(token: str) -> Bot:
    return Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True))


async def set_commands(bot: Bot) -> None:
    for lang, cmds in COMMANDS.items():
        await bot.set_my_commands(
            [BotCommand(command=c, description=d) for c, d in cmds],
            language_code=None if lang == "en" else lang,
        )


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN is not set. Copy .env.example to .env and fill it in.")
    engine = make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)
    bot = make_bot(settings.bot_token)
    dp = build_dispatcher(sessionmaker, settings)
    await set_commands(bot)
    log.info("bot started")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
