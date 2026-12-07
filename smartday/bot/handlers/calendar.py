"""Inline calendar + time picker.

The calendar's purpose is kept in FSM data under ``cal``:
    {"target": "task", "id": 5}       -> set the task's date / reminder
    {"target": "rem", "text": "..."}  -> create a reminder
"""

from __future__ import annotations

import datetime as dt
import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.bot import smart, views
from smartday.bot.callbacks import CalCb
from smartday.bot.states import Form
from smartday.db.models import User
from smartday.i18n import Translator
from smartday.parsing.dates import parse
from smartday.parsing.recurrence import local_now, to_utc
from smartday.services.errors import InvalidInput
from smartday.services.tasks import TaskService

router = Router(name="calendar")


async def _ctx(state: FSMContext) -> dict | None:
    return (await state.get_data()).get("cal")


async def _expired(cq: CallbackQuery, tr: Translator) -> None:
    await cq.answer(tr("cancelled"))
    if isinstance(cq.message, Message):
        await cq.message.edit_reply_markup(reply_markup=None)


@router.callback_query(CalCb.filter(F.a == "nav"))
async def nav(cq: CallbackQuery, callback_data: CalCb, user: User, tr: Translator, state: FSMContext) -> None:
    ctx = await _ctx(state)
    if ctx is None:
        await _expired(cq, tr)
        return
    today = local_now(user.timezone).date()
    text = cq.message.html_text if isinstance(cq.message, Message) and cq.message.text else tr("tasks.pick_date")
    if "🕒" in text:
        text = tr("tasks.pick_date")
    await views.show(
        cq, (text, K.calendar_kb(tr, callback_data.y, callback_data.m, today, allow_no_date=ctx["target"] == "task"))
    )


@router.callback_query(CalCb.filter(F.a == "day"))
async def day(cq: CallbackQuery, callback_data: CalCb, user: User, tr: Translator, state: FSMContext) -> None:
    ctx = await _ctx(state)
    if ctx is None:
        await _expired(cq, tr)
        return
    d = dt.date(callback_data.y, callback_data.m, callback_data.d)
    today = local_now(user.timezone).date()
    await views.show(
        cq, (tr("tasks.pick_time", date=tr.date(d, today)), K.time_picker(tr, d, allow_no_time=ctx["target"] == "task"))
    )


async def _apply(
    event: Message | CallbackQuery, session: AsyncSession, user: User, tr: Translator, state: FSMContext,
    ctx: dict, when: dt.datetime | None, all_day: bool = False,
) -> None:
    if ctx["target"] == "task":
        if when is not None and not all_day and to_utc(when, user.timezone) <= dt.datetime.now(dt.UTC):
            raise InvalidInput("err.in_past")
        task = await TaskService(session, user).set_due(int(ctx["id"]), when, remind=not all_day, all_day=all_day)
        await state.clear()
        await views.show(event, await views.task_card(session, user, tr, task))
        return
    assert when is not None
    out = await smart.finalize(session, user, tr, ctx["text"], when, None, True, "rem", dt.datetime.now(dt.UTC))
    await out.apply_state(state)
    await views.show(event, (out.text, out.markup))  # type: ignore[arg-type]


@router.callback_query(CalCb.filter(F.a == "time"))
async def time_chosen(cq: CallbackQuery, callback_data: CalCb, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    ctx = await _ctx(state)
    if ctx is None:
        await _expired(cq, tr)
        return
    tm = dt.time(int(callback_data.v[:2]), int(callback_data.v[2:]))
    when = dt.datetime.combine(dt.date(callback_data.y, callback_data.m, callback_data.d), tm)
    await _apply(cq, session, user, tr, state, ctx, when)


@router.callback_query(CalCb.filter(F.a == "notime"))
async def no_time(cq: CallbackQuery, callback_data: CalCb, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    ctx = await _ctx(state)
    if ctx is None or ctx["target"] != "task":
        await _expired(cq, tr)
        return
    when = dt.datetime.combine(dt.date(callback_data.y, callback_data.m, callback_data.d), dt.time())
    await _apply(cq, session, user, tr, state, ctx, when, all_day=True)


@router.callback_query(CalCb.filter(F.a == "nodate"))
async def no_date(cq: CallbackQuery, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    ctx = await _ctx(state)
    if ctx is None or ctx["target"] != "task":
        await _expired(cq, tr)
        return
    await _apply(cq, session, user, tr, state, ctx, None, all_day=True)


@router.callback_query(CalCb.filter(F.a == "type"))
async def ask_typed(cq: CallbackQuery, callback_data: CalCb, tr: Translator, state: FSMContext) -> None:
    ctx = await _ctx(state)
    if ctx is None:
        await _expired(cq, tr)
        return
    await state.set_state(Form.time_typed)
    await state.update_data(date=dt.date(callback_data.y, callback_data.m, callback_data.d).isoformat())
    await views.show(cq, (tr("tasks.type_time"), K.cancel_only(tr)))


def parse_time(text: str) -> dt.time | None:
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.\s](\d{2}))?\s*", text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        return dt.time(h, mi) if h < 24 and mi < 60 else None
    p = parse(text, dt.datetime(2000, 1, 1))
    if p.has_time and not p.has_date and p.when is not None and not p.text:
        return p.when.time()
    return None


@router.message(Form.time_typed, F.text)
async def typed(message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    data = await state.get_data()
    tm = parse_time(message.text or "")
    if tm is None or "cal" not in data:
        await message.answer(tr("err.time"))
        return
    when = dt.datetime.combine(dt.date.fromisoformat(data["date"]), tm)
    try:
        await _apply(message, session, user, tr, state, data["cal"], when)
    except InvalidInput as e:
        await message.answer(tr(e.key))


@router.callback_query(CalCb.filter(F.a == "cancel"))
async def cancel(cq: CallbackQuery, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    await views.show(cq, (tr("cancelled"), K.kb([])))
