"""Shopping lists, items and sharing."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.bot import views
from smartday.bot.callbacks import ItemCb, ListCb, Nav
from smartday.bot.states import Form
from smartday.db.models import ListItem, User, UserList
from smartday.i18n import Translator, esc, t
from smartday.services.lists import ListService

router = Router(name="lists")
log = logging.getLogger(__name__)


async def notify_members(bot: Bot, session: AsyncSession, user: User, author_name: str, lst: UserList, items: list[ListItem]) -> None:
    """Tell other members what was added (only item names, only to list members)."""
    members = await ListService(session, user).members(lst.id)
    names = ", ".join(esc(i.text) for i in items)
    for m in members:
        if m.user_id == user.id:
            continue
        other = await session.get(User, m.user_id)
        if other is None or other.is_blocked:
            continue
        try:
            await bot.send_message(
                m.user_id,
                t(other.language, "lists.member_added", name=esc(author_name), title=esc(lst.title), items=names),
                reply_markup=K.kb([[K.btn("🛒 " + lst.title, ListCb(a="open", id=lst.id))]]),
            )
        except Exception:
            log.info("could not notify a list member")


@router.callback_query(ListCb.filter(F.a == "open"))
async def open_list(cq: CallbackQuery, callback_data: ListCb, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    lst = await ListService(session, user).get(callback_data.id)
    await views.show(cq, await views.list_view(session, user, tr, lst, callback_data.page))


@router.callback_query(ItemCb.filter(F.a == "tog"))
async def toggle(cq: CallbackQuery, callback_data: ItemCb, session: AsyncSession, user: User, tr: Translator) -> None:
    svc = ListService(session, user)
    await svc.toggle(callback_data.id)
    lst = await svc.get(callback_data.lid)
    await views.show(cq, await views.list_view(session, user, tr, lst, callback_data.page))


@router.callback_query(ListCb.filter(F.a == "add"))
async def ask_items(cq: CallbackQuery, callback_data: ListCb, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await ListService(session, user).get(callback_data.id)
    await state.set_state(Form.list_items)
    await state.set_data({"list_id": callback_data.id})
    await views.show(cq, (tr("lists.ask_items"), K.cancel_only(tr)))


async def add_to_list(
    message: Message, bot: Bot, session: AsyncSession, user: User, tr: Translator, list_id: int, text: str, author: str
) -> None:
    svc = ListService(session, user)
    items = await svc.add_items(list_id, text)
    lst = await svc.get(list_id)
    await session.commit()
    _, markup = await views.list_view(session, user, tr, lst)
    await message.answer(
        tr("lists.added", title=esc(lst.title), items=", ".join(esc(i.text) for i in items)),
        reply_markup=K.kb([[K.btn(tr("btn.undo"), K.UndoCb())], *markup.inline_keyboard]),
    )
    await notify_members(bot, session, user, author, lst, items)


@router.message(Form.list_items, F.text)
async def items_typed(message: Message, bot: Bot, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    author = message.from_user.full_name if message.from_user else tr("lists.someone")
    await add_to_list(message, bot, session, user, tr, int(data["list_id"]), message.text or "", author)


@router.callback_query(ListCb.filter(F.a == "clear"))
async def clear(cq: CallbackQuery, callback_data: ListCb, session: AsyncSession, user: User, tr: Translator) -> None:
    svc = ListService(session, user)
    n = await svc.clear_checked(callback_data.id)
    lst = await svc.get(callback_data.id)
    await cq.answer(tr("lists.cleared", n=n))
    await views.show(cq, await views.list_view(session, user, tr, lst))


@router.callback_query(ListCb.filter(F.a.in_({"share", "newlink"})))
async def share(cq: CallbackQuery, callback_data: ListCb, bot: Bot, session: AsyncSession, user: User, tr: Translator) -> None:
    svc = ListService(session, user)
    lst = await svc.get(callback_data.id)
    token = await svc.invite_token(lst.id, regenerate=callback_data.a == "newlink")
    me = await bot.me()
    link = f"https://t.me/{me.username}?start=join_{token}"
    await views.show(cq, (tr("lists.share", title=esc(lst.title), link=link), K.share_view(tr, lst.id)))


@router.callback_query(ListCb.filter(F.a.in_({"del", "leave"})))
async def ask_remove(cq: CallbackQuery, callback_data: ListCb, session: AsyncSession, user: User, tr: Translator) -> None:
    lst = await ListService(session, user).get(callback_data.id)
    key = "lists.confirm_delete" if callback_data.a == "del" else "lists.confirm_leave"
    yes = ListCb(a="delok" if callback_data.a == "del" else "leaveok", id=lst.id)
    await views.show(cq, (tr(key, title=esc(lst.title)), K.confirm(tr, yes, ListCb(a="open", id=lst.id))))


@router.callback_query(ListCb.filter(F.a.in_({"delok", "leaveok"})))
async def remove(cq: CallbackQuery, callback_data: ListCb, session: AsyncSession, user: User, tr: Translator) -> None:
    svc = ListService(session, user)
    if callback_data.a == "delok":
        await svc.delete(callback_data.id)
        note = tr("deleted")
    else:
        await svc.leave(callback_data.id)
        note = tr("lists.left")
    text, markup = await views.lists(session, user, tr)
    await views.show(cq, (note + "\n\n" + text, markup))


@router.callback_query(ListCb.filter(F.a == "new"))
async def ask_title(cq: CallbackQuery, tr: Translator, state: FSMContext) -> None:
    await state.set_state(Form.list_title)
    await views.show(cq, (tr("lists.ask_title"), K.kb([[K.btn(tr("btn.cancel"), Nav(to="lists"))]])))


@router.message(Form.list_title, F.text)
async def create_list(message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    lst = await ListService(session, user).create(message.text or "")
    await state.clear()
    await views.show(message, await views.list_view(session, user, tr, lst))
