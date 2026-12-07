"""Settings and the onboarding steps that reuse them (language, timezone, quiet hours)."""

from __future__ import annotations

import datetime as dt

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from smartday.bot import keyboards as K
from smartday.bot import views
from smartday.bot.callbacks import SetCb
from smartday.bot.states import Form
from smartday.db.models import User
from smartday.i18n import Translator
from smartday.parsing.recurrence import local_now
from smartday.services import users as user_service
from smartday.services.errors import InvalidInput

router = Router(name="settings")


async def _finish_tz(event: Message | CallbackQuery, user: User, tz: str, state: FSMContext) -> None:
    user_service.set_timezone(user, tz)
    await state.clear()
    tr = Translator(user.language)
    saved = tr("set.tz_saved", tz=tz, now=f"{local_now(tz):%H:%M}")
    target = event.message if isinstance(event, CallbackQuery) else event
    if isinstance(event, CallbackQuery):
        await event.answer()
    if not isinstance(target, Message):
        return
    if not user.onboarded:
        user.onboarded = True
        if isinstance(event, CallbackQuery):
            await target.edit_text(saved)
        else:
            await target.answer(saved)
        await target.answer(tr("onb.tour"), reply_markup=K.main_menu(tr))
        return
    if isinstance(event, CallbackQuery):
        await target.edit_text(saved, reply_markup=K.kb([K.back_row(tr, "set")]))
    else:
        await target.answer(saved, reply_markup=K.kb([K.back_row(tr, "set")]))


@router.callback_query(SetCb.filter(F.a == "lang"))
async def lang_menu(cq: CallbackQuery, tr: Translator) -> None:
    await views.show(cq, ("🌐", K.languages(back=True, tr=tr)))


@router.callback_query(SetCb.filter(F.a == "setlang"))
async def set_lang(cq: CallbackQuery, callback_data: SetCb, user: User) -> None:
    user_service.set_language(user, callback_data.v)
    tr = Translator(user.language)
    if not user.onboarded:
        await views.show(cq, (tr("onb.tz"), K.timezones(tr, back=False)))
        return
    await cq.answer(tr("set.lang_saved"))
    if isinstance(cq.message, Message):
        await cq.message.answer(tr("set.lang_saved"), reply_markup=K.main_menu(tr))
        text, markup = views.settings(tr, user)
        await cq.message.edit_text(text, reply_markup=markup)


@router.callback_query(SetCb.filter(F.a == "tz"))
async def tz_menu(cq: CallbackQuery, tr: Translator) -> None:
    await views.show(cq, (tr("onb.tz"), K.timezones(tr)))


@router.callback_query(SetCb.filter(F.a == "settz"))
async def set_tz(cq: CallbackQuery, callback_data: SetCb, user: User, state: FSMContext) -> None:
    await _finish_tz(cq, user, callback_data.v, state)


@router.callback_query(SetCb.filter(F.a == "tzman"))
async def tz_manual(cq: CallbackQuery, tr: Translator, state: FSMContext) -> None:
    await state.set_state(Form.tz_manual)
    await views.show(cq, (tr("onb.tz_manual"), K.cancel_only(tr)))


@router.message(Form.tz_manual, F.text)
async def tz_typed(message: Message, user: User, tr: Translator, state: FSMContext) -> None:
    try:
        tz = user_service.parse_timezone(message.text or "")
    except InvalidInput:
        await message.answer(tr("err.timezone"))
        return
    await _finish_tz(message, user, tz, state)


@router.callback_query(SetCb.filter(F.a == "quiet"))
async def quiet_menu(cq: CallbackQuery, tr: Translator) -> None:
    await views.show(cq, (tr("set.quiet_info"), K.quiet(tr)))


@router.callback_query(SetCb.filter(F.a == "setquiet"))
async def set_quiet(cq: CallbackQuery, callback_data: SetCb, user: User, tr: Translator) -> None:
    if callback_data.v == "off":
        user_service.set_quiet_hours(user, None, None)
    else:
        s, e = callback_data.v.split("-")
        user_service.set_quiet_hours(user, dt.time.fromisoformat(s), dt.time.fromisoformat(e))
    await cq.answer(tr("set.quiet_saved", quiet=views.quiet_text(tr, user)))
    await views.show(cq, views.settings(tr, user))
