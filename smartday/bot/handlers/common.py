"""Start/onboarding, menu navigation, help, cancel, undo."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.config import Settings
from smartday.bot import keyboards as K
from smartday.bot import views
from smartday.bot.callbacks import CalCb, Nav, UndoCb
from smartday.db.models import User
from smartday.i18n import Translator, esc, t
from smartday.services import undo
from smartday.services.errors import DomainError
from smartday.services.lists import ListService

router = Router(name="common")
log = logging.getLogger(__name__)


async def open_section(event: Message | CallbackQuery, section: str, page: int, session: AsyncSession, user: User, tr: Translator) -> None:
    if section == "day":
        screen = await views.day(session, user, tr)
    elif section == "tasks":
        screen = await views.tasks(session, user, tr, page)
    elif section == "done":
        screen = await views.done_tasks(session, user, tr, page)
    elif section == "rems":
        screen = await views.reminders(session, user, tr, page)
    elif section == "lists":
        screen = await views.lists(session, user, tr)
    elif section == "notes":
        screen = await views.notes(session, user, tr, page)
    elif section == "set":
        screen = views.settings(tr, user)
    else:
        screen = views.menu(tr)
    await views.show(event, screen)


async def _join(message: Message, bot: Bot, session: AsyncSession, user: User, tr: Translator, token: str) -> None:
    try:
        lst, new = await ListService(session, user).join(token)
    except DomainError as e:
        await message.answer(tr(e.key))
        return
    await message.answer(tr("lists.joined" if new else "lists.already_member", title=esc(lst.title)))
    if new and lst.owner_id != user.id:
        owner = await session.get(User, lst.owner_id)
        name = esc(message.from_user.full_name) if message.from_user else t(owner.language if owner else "en", "lists.someone")
        try:
            await bot.send_message(lst.owner_id, t(owner.language if owner else "en", "lists.member_joined", title=esc(lst.title), name=name))
        except Exception:
            log.info("could not notify list owner")


@router.message(CommandStart())
async def start(
    message: Message, command: CommandObject, bot: Bot, session: AsyncSession, user: User, tr: Translator,
    state: FSMContext, settings: Settings,
) -> None:
    await state.clear()
    if command.args and command.args.startswith("join_"):
        await _join(message, bot, session, user, tr, command.args[5:])
    if settings.demo_mode:
        await message.answer(tr("demo.banner", hours=settings.demo_ttl_hours))
    if not user.onboarded:
        await message.answer(t(user.language, "onb.welcome"), reply_markup=K.languages(back=False))
        return
    await message.answer(tr("menu.title"), reply_markup=K.main_menu(tr))


@router.message(Command("menu"))
async def menu_cmd(message: Message, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    await message.answer(tr("menu.title"), reply_markup=K.main_menu(tr))
    await message.answer("👇", reply_markup=K.inline_menu(tr))


@router.message(Command("help"))
async def help_cmd(message: Message, tr: Translator, settings: Settings) -> None:
    await message.answer(tr("help"), reply_markup=K.main_menu(tr))
    if settings.demo_mode:
        await message.answer(tr("demo.banner", hours=settings.demo_ttl_hours))


@router.message(Command("cancel"))
async def cancel_cmd(message: Message, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    await message.answer(tr("cancelled"), reply_markup=K.main_menu(tr))


@router.message(Command("app"))
async def app_cmd(message: Message, tr: Translator, settings: Settings, state: FSMContext) -> None:
    await state.clear()
    if not settings.webapp_url:
        await message.answer(tr("app.off"))
        return
    await message.answer(tr("app.text"), reply_markup=K.webapp(tr, settings.webapp_url))


_COMMANDS = {"today": "day", "tasks": "tasks", "reminders": "rems", "lists": "lists", "notes": "notes", "settings": "set"}


@router.message(Command(*_COMMANDS))
async def section_cmd(message: Message, command: CommandObject, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    await open_section(message, _COMMANDS[command.command], 0, session, user, tr)


@router.message(F.text.in_(K.menu_text_to_section()))
async def menu_button(message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    await open_section(message, K.menu_text_to_section()[message.text or ""], 0, session, user, tr)


@router.callback_query(Nav.filter())
async def nav(cq: CallbackQuery, callback_data: Nav, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    await open_section(cq, callback_data.to, callback_data.page, session, user, tr)


@router.callback_query(CalCb.filter(F.a == "noop"))
async def noop(cq: CallbackQuery) -> None:
    await cq.answer()


async def _undo(session: AsyncSession, user: User, tr: Translator) -> str:
    label = await undo.undo_last(session, user.id)
    if label is None:
        return tr("nothing_to_undo")
    return tr("undone", what=tr(f"undo.{label}"))


@router.message(Command("undo"))
async def undo_cmd(message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    await message.answer(await _undo(session, user, tr))


@router.callback_query(UndoCb.filter())
async def undo_btn(cq: CallbackQuery, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    text = await _undo(session, user, tr)
    if isinstance(cq.message, Message):
        await cq.message.edit_text(text)
    await cq.answer()
