"""Bot assembly and entry point: ``python -m smartday.bot``."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, MenuButtonCommands, MenuButtonWebApp, WebAppInfo
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.ai.providers import AIProvider, make_provider
from smartday.ai.speech import Transcriber, make_transcriber
from smartday.bot.fsm_storage import DbStorage
from smartday.bot.handlers import admin, calendar, common, insights, lists, notes, quick, reminders, tasks
from smartday.bot.handlers import settings as settings_handlers
from smartday.bot.middlewares import (
    DbSessionMiddleware,
    ErrorReplyMiddleware,
    RateLimitMiddleware,
    install_request_middlewares,
)
from smartday.config import Settings, get_settings
from smartday.db.session import make_engine, make_sessionmaker
from smartday.logging_setup import setup_logging

log = logging.getLogger(__name__)

COMMANDS = {
    "uk": [
        ("menu", "Головне меню"), ("today", "Мій день"), ("tasks", "Завдання"), ("reminders", "Нагадування"),
        ("lists", "Списки"), ("notes", "Нотатки"), ("stats", "Статистика тижня"), ("settings", "Налаштування"),
        ("export", "Мої дані: експорт і видалення"), ("undo", "Скасувати останню дію"), ("help", "Довідка"),
    ],
    "en": [
        ("menu", "Main menu"), ("today", "My day"), ("tasks", "Tasks"), ("reminders", "Reminders"),
        ("lists", "Lists"), ("notes", "Notes"), ("stats", "Weekly statistics"), ("settings", "Settings"),
        ("export", "My data: export and delete"), ("undo", "Undo last action"), ("help", "Help"),
    ],
    "ru": [
        ("menu", "Главное меню"), ("today", "Мой день"), ("tasks", "Задачи"), ("reminders", "Напоминания"),
        ("lists", "Списки"), ("notes", "Заметки"), ("stats", "Статистика недели"), ("settings", "Настройки"),
        ("export", "Мои данные: экспорт и удаление"), ("undo", "Отменить последнее действие"), ("help", "Справка"),
    ],
}
APP_COMMAND = {"uk": "📱 Застосунок", "en": "📱 App", "ru": "📱 Приложение"}
DEMO_COMMAND = {"uk": "Заповнити демо-даними", "en": "Fill with demo data", "ru": "Заполнить демо-данными"}


_FROM_SETTINGS: object = object()
# order matters: specific routers first, free-text catch-all (quick) last
HANDLER_MODULES = (
    admin, common, settings_handlers, insights, tasks, reminders, calendar, lists, notes, quick,
)


def build_dispatcher(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    ai_provider: AIProvider | None | object = _FROM_SETTINGS,
    transcriber: Transcriber | None | object = _FROM_SETTINGS,
) -> Dispatcher:
    """AI provider and transcriber come from settings unless given explicitly (tests pass fakes)."""
    dp = Dispatcher(storage=DbStorage(sessionmaker))
    dp["settings"] = settings
    dp["ai_provider"] = make_provider(settings) if ai_provider is _FROM_SETTINGS else ai_provider
    dp["transcriber"] = make_transcriber(settings) if transcriber is _FROM_SETTINGS else transcriber
    log.info(
        "AI: %s, voice: %s",
        getattr(dp["ai_provider"], "name", "off (basic mode)"),
        "on" if dp["transcriber"] else "off",
    )
    dp.update.outer_middleware(RateLimitMiddleware(settings.rate_limit_per_minute))
    dp.update.outer_middleware(ErrorReplyMiddleware(sessionmaker))
    dp.update.outer_middleware(DbSessionMiddleware(sessionmaker))
    # aiogram registers its FSM middleware first; moving it after ours makes it read the dialog state
    # inside the update's DB session (one query instead of two, and no extra connection)
    dp.update.outer_middleware.unregister(dp.fsm)
    dp.update.outer_middleware.register(dp.fsm)
    dp.include_routers(*(m.router for m in HANDLER_MODULES))
    return dp


def make_bot(token: str) -> Bot:
    bot = Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True))
    return install_request_middlewares(bot)


async def set_commands(bot: Bot, demo_mode: bool = False, webapp: bool = False) -> None:
    """Per-language command menus. /admin is intentionally not listed."""
    for lang, cmds in COMMANDS.items():
        items = [*([("app", APP_COMMAND[lang])] if webapp else []), *cmds]
        if demo_mode:
            items = [("demo", DEMO_COMMAND[lang]), *items]
        await bot.set_my_commands(
            [BotCommand(command=c, description=d) for c, d in items],
            language_code=None if lang == "en" else lang,
        )


async def set_menu_button(bot: Bot, webapp_url: str) -> None:
    """The button next to the message field opens the Mini App (or the command list without one)."""
    if webapp_url:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="SmartDay", web_app=WebAppInfo(url=webapp_url)))
    else:
        await bot.set_chat_menu_button(menu_button=MenuButtonCommands())


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN is not set. Copy .env.example to .env and fill it in.")
    engine = make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)
    bot = make_bot(settings.bot_token)
    dp = build_dispatcher(sessionmaker, settings)
    await set_commands(bot, settings.demo_mode, webapp=bool(settings.webapp_url))
    await set_menu_button(bot, settings.webapp_url)
    log.info("bot started")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
