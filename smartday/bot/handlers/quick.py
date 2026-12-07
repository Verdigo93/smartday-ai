"""Free text and forwarded messages -> task / reminder / note / list item.

Registered LAST so that commands, menu buttons and dialog states win.
"""

from __future__ import annotations

import datetime as dt

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.bot import smart, views
from smartday.bot.callbacks import QuickCb
from smartday.bot.handlers.lists import add_to_list
from smartday.db.models import User
from smartday.i18n import Translator, esc
from smartday.services.lists import ListService
from smartday.services.notes import NoteService

router = Router(name="quick")


def _message_text(message: Message) -> str:
    return (message.text or message.caption or "").strip()


@router.message(StateFilter(None), F.forward_origin)
async def forwarded(message: Message, tr: Translator, state: FSMContext) -> None:
    text = _message_text(message)
    if not text:
        await message.answer(tr("err.text_only"))
        return
    await state.set_data({"pending": text})
    await message.answer(tr("quick.forwarded", text=esc(text[:300])), reply_markup=K.quick_actions(tr))


@router.message(StateFilter(None), F.text, ~F.text.startswith("/"))
async def free_text(message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    out = await smart.from_text(session, user, tr, message.text or "")
    await out.apply_state(state)
    await message.answer(out.text, reply_markup=out.markup)


async def _pending(cq: CallbackQuery, tr: Translator, state: FSMContext) -> str | None:
    text = (await state.get_data()).get("pending")
    if not text:
        await cq.answer(tr("cancelled"))
        if isinstance(cq.message, Message):
            await cq.message.edit_reply_markup(reply_markup=None)
    return text


@router.callback_query(QuickCb.filter(F.a.in_({"task", "rem"})))
async def as_task_or_rem(cq: CallbackQuery, callback_data: QuickCb, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    text = await _pending(cq, tr, state)
    if text is None:
        return
    out = await smart.from_text(session, user, tr, text, kind=callback_data.a)
    await out.apply_state(state)
    await views.show(cq, (out.text, out.markup))  # type: ignore[arg-type]


@router.callback_query(QuickCb.filter(F.a == "note"))
async def as_note(cq: CallbackQuery, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    text = await _pending(cq, tr, state)
    if text is None:
        return
    await NoteService(session, user).create(text)
    await state.clear()
    await views.show(cq, (tr("notes.saved"), K.created(tr)))


@router.callback_query(QuickCb.filter(F.a == "list"))
async def as_list(cq: CallbackQuery, bot: Bot, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    text = await _pending(cq, tr, state)
    if text is None:
        return
    svc = ListService(session, user)
    await svc.ensure_default(tr("lists.default"))
    lists = await svc.all()
    if len(lists) == 1:
        await state.clear()
        await cq.answer()
        if isinstance(cq.message, Message):
            await cq.message.delete()
            await add_to_list(cq.message, bot, session, user, tr, lists[0].id, text, cq.from_user.full_name)
        return
    await views.show(cq, (tr("lists.pick"), K.pick_list(tr, lists)))


@router.callback_query(QuickCb.filter(F.a == "tolist"))
async def to_list(cq: CallbackQuery, callback_data: QuickCb, bot: Bot, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    text = await _pending(cq, tr, state)
    if text is None:
        return
    await state.clear()
    await cq.answer()
    if isinstance(cq.message, Message):
        await cq.message.delete()
        await add_to_list(cq.message, bot, session, user, tr, int(callback_data.v), text, cq.from_user.full_name)


@router.callback_query(QuickCb.filter(F.a == "ampm"))
async def ampm(cq: CallbackQuery, callback_data: QuickCb, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    amb = (await state.get_data()).get("amb")
    if not amb:
        await cq.answer(tr("cancelled"))
        return
    pick = callback_data.v
    when = dt.datetime.fromisoformat(amb[pick])
    rule = amb["ra"] if pick == "a" else amb["rb"]
    out = await smart.finalize(session, user, tr, amb["title"], when, rule, True, amb["kind"], dt.datetime.now(dt.UTC))
    await out.apply_state(state)
    await views.show(cq, (out.text, out.markup))  # type: ignore[arg-type]


@router.callback_query(QuickCb.filter(F.a == "cancel"))
async def cancel(cq: CallbackQuery, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    await views.show(cq, (tr("cancelled"), K.kb([])))


@router.message(F.voice | F.audio | F.video_note)
async def voice_stub(message: Message, tr: Translator) -> None:
    # Voice recognition arrives in stage 2.
    await message.answer(tr("err.text_only"))


@router.message()
async def fallback(message: Message, tr: Translator, state: FSMContext) -> None:
    if await state.get_state() is not None:
        await message.answer(tr("err.text_only"))
        return
    await message.answer(tr("help"), reply_markup=K.main_menu(tr))
