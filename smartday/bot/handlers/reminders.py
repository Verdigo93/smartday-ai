"""Reminder screens and the buttons on a delivered reminder."""

from __future__ import annotations

import datetime as dt

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.bot import smart, views
from smartday.bot.callbacks import QuickCb, RemCb
from smartday.bot.states import Form
from smartday.db.models import User
from smartday.i18n import Translator, esc
from smartday.parsing.recurrence import local_now, to_local
from smartday.services.reminders import ReminderService

router = Router(name="reminders")


@router.callback_query(RemCb.filter(F.a == "open"))
async def open_rem(cq: CallbackQuery, callback_data: RemCb, session: AsyncSession, user: User, tr: Translator) -> None:
    rem = await ReminderService(session, user).get(callback_data.id)
    await views.show(cq, views.reminder_card(tr, user, rem))


@router.callback_query(RemCb.filter(F.a == "del"))
async def ask_delete(cq: CallbackQuery, callback_data: RemCb, session: AsyncSession, user: User, tr: Translator) -> None:
    rem = await ReminderService(session, user).get(callback_data.id)
    await views.show(
        cq,
        (tr("rems.confirm_delete", text=esc(rem.text)), K.confirm(tr, RemCb(a="delok", id=rem.id), RemCb(a="open", id=rem.id))),
    )


@router.callback_query(RemCb.filter(F.a == "delok"))
async def delete(cq: CallbackQuery, callback_data: RemCb, session: AsyncSession, user: User, tr: Translator) -> None:
    await ReminderService(session, user).delete(callback_data.id)
    text, markup = await views.reminders(session, user, tr)
    await views.show(cq, (tr("deleted") + "\n\n" + text, K.kb([[K.btn(tr("btn.undo"), K.UndoCb())], *markup.inline_keyboard])))


@router.callback_query(RemCb.filter(F.a == "done"))
async def done(cq: CallbackQuery, callback_data: RemCb, session: AsyncSession, user: User, tr: Translator) -> None:
    rem = await ReminderService(session, user).mark_done(callback_data.id)
    await views.show(cq, (tr("rems.done", text=esc(rem.text)), K.created(tr)))


@router.callback_query(RemCb.filter(F.a.in_({"s15", "s60", "tmr"})))
async def snooze(cq: CallbackQuery, callback_data: RemCb, session: AsyncSession, user: User, tr: Translator) -> None:
    svc = ReminderService(session, user)
    if callback_data.a == "tmr":
        rem = await svc.snooze_tomorrow(callback_data.id)
    else:
        rem = await svc.snooze(callback_data.id, dt.timedelta(minutes=15 if callback_data.a == "s15" else 60))
    when = tr.when(to_local(rem.next_run_at, user.timezone), local_now(user.timezone))
    await views.show(cq, (tr("rems.snoozed", when=when, text=esc(rem.text)), K.created(tr)))


@router.callback_query(QuickCb.filter(F.a == "newrem"))
async def ask_new(cq: CallbackQuery, tr: Translator, state: FSMContext) -> None:
    await state.set_state(Form.reminder_text)
    await state.set_data({})
    await views.show(cq, (tr("rems.ask_text"), K.cancel_only(tr)))


@router.message(Form.reminder_text, F.text)
async def create(message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    out = await smart.from_text(session, user, tr, message.text or "", kind="rem")
    await out.apply_state(state)
    await message.answer(out.text, reply_markup=out.markup)
