"""Statistics, digest settings, the user's own data (export / delete) and demo mode."""

from __future__ import annotations

import datetime as dt

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message, ReplyKeyboardRemove
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.bot import reports, views
from smartday.bot.callbacks import DataCb, DemoCb, DigCb, StatsCb
from smartday.config import Settings
from smartday.db.models import User
from smartday.i18n import Translator
from smartday.services import account, demo, digests, metrics

router = Router(name="insights")


# ------------------------------------------------------------------ statistics
@router.message(Command("stats"))
async def stats_cmd(message: Message, session: AsyncSession, user: User, tr: Translator) -> None:
    await metrics.incr(session, metrics.STATS_VIEWED)
    await views.show(message, await reports.stats_screen(session, user, tr))


@router.callback_query(StatsCb.filter())
async def stats_cb(
    cq: CallbackQuery, callback_data: StatsCb, session: AsyncSession, user: User, tr: Translator
) -> None:
    if callback_data.off == 0:
        await metrics.incr(session, metrics.STATS_VIEWED)
    await views.show(cq, await reports.stats_screen(session, user, tr, callback_data.off))


# ------------------------------------------------------------------ digest settings
def _digest_screen(tr: Translator, user: User) -> views.Screen:
    def fmt(t: dt.time | None) -> str:
        return f"{t:%H:%M}" if t else tr("dig.off")

    weekly = tr("dig.on") if user.weekly_digest else tr("dig.off")
    text = tr("dig.title", morning=fmt(user.morning_at), evening=fmt(user.evening_at), weekly=weekly)
    return text, K.digests_kb(tr, user.weekly_digest)


@router.callback_query(DigCb.filter(F.a == "open"))
async def digests_open(cq: CallbackQuery, user: User, tr: Translator) -> None:
    await views.show(cq, _digest_screen(tr, user))


@router.callback_query(DigCb.filter(F.a.in_({"m", "e"})))
async def digests_pick(cq: CallbackQuery, callback_data: DigCb, tr: Translator) -> None:
    key = "dig.pick_m" if callback_data.a == "m" else "dig.pick_e"
    await views.show(cq, (tr(key), K.digest_times(tr, callback_data.a)))


@router.callback_query(DigCb.filter(F.a.in_({"setm", "sete", "w"})))
async def digests_set(cq: CallbackQuery, callback_data: DigCb, user: User, tr: Translator) -> None:
    if callback_data.a == "w":
        user.weekly_digest = not user.weekly_digest
    else:
        allowed = {t.replace(":", "") for t in (K.MORNING_TIMES if callback_data.a == "setm" else K.EVENING_TIMES)}
        v = callback_data.v
        if v != "off" and v not in allowed:
            await cq.answer()
            return
        value = None if v == "off" else dt.time(int(v[:2]), int(v[2:]))
        if callback_data.a == "setm":
            user.morning_at = value
        else:
            user.evening_at = value
    digests.reschedule(user)
    text, markup = _digest_screen(tr, user)
    await views.show(cq, (text, markup))


# ------------------------------------------------------------------ my data
@router.message(Command("export", "mydata"))
async def data_cmd(message: Message, tr: Translator) -> None:
    await views.show(message, (tr("data.title"), K.my_data(tr)))


@router.callback_query(DataCb.filter(F.a == "open"))
async def data_open(cq: CallbackQuery, tr: Translator) -> None:
    await views.show(cq, (tr("data.title"), K.my_data(tr)))


@router.callback_query(DataCb.filter(F.a.in_({"json", "csv", "ics"})))
async def data_export(
    cq: CallbackQuery, callback_data: DataCb, session: AsyncSession, user: User, tr: Translator
) -> None:
    now = dt.datetime.now(dt.UTC)
    data = await account.collect(session, user)
    stamp = f"{now:%Y%m%d}"
    if callback_data.a == "json":
        payload, name = account.to_json(data, now), f"smartday-{stamp}.json"
    elif callback_data.a == "csv":
        payload, name = account.to_csv_zip(data), f"smartday-{stamp}-csv.zip"
    else:
        payload, name = account.to_ics(data, now), f"smartday-{stamp}.ics"
    await metrics.incr(session, metrics.EXPORT, now=now)
    await cq.answer()
    if isinstance(cq.message, Message):
        await cq.message.answer_document(BufferedInputFile(payload, filename=name), caption=tr("data.export_caption"))


@router.callback_query(DataCb.filter(F.a == "del"))
async def data_delete_ask(cq: CallbackQuery, session: AsyncSession, user: User, tr: Translator) -> None:
    c = await account.counts(session, user)
    text = tr("data.confirm_delete", tasks=c.tasks, reminders=c.reminders, notes=c.notes, lists=c.lists)
    if c.shared_lists:
        text += tr("data.shared_warning", n=c.shared_lists)
    await views.show(cq, (text, K.confirm_delete_all(tr)))


@router.callback_query(DataCb.filter(F.a == "delok"))
async def data_delete(cq: CallbackQuery, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    await account.delete_everything(session, user.id)
    await session.commit()  # the user's decision must not depend on the goodbye message being delivered
    await cq.answer()
    if isinstance(cq.message, Message):
        await cq.message.edit_text(tr("data.deleted"))
        await cq.message.answer("👋", reply_markup=ReplyKeyboardRemove())


# ------------------------------------------------------------------ demo mode
@router.message(Command("demo"))
async def demo_cmd(message: Message, session: AsyncSession, user: User, tr: Translator, settings: Settings) -> None:
    if not settings.demo_mode:
        await message.answer(tr("demo.off"))
        return
    if await demo.has_data(session, user):
        await message.answer(tr("demo.confirm"), reply_markup=K.demo_confirm(tr))
        return
    await demo.seed(session, user)
    await message.answer(tr("demo.done"), reply_markup=K.main_menu(tr))


@router.callback_query(DemoCb.filter(F.a == "run"))
async def demo_run(cq: CallbackQuery, session: AsyncSession, user: User, tr: Translator, settings: Settings) -> None:
    if not settings.demo_mode:
        await cq.answer(tr("demo.off"), show_alert=True)
        return
    await demo.seed(session, user)
    await cq.answer()
    if isinstance(cq.message, Message):
        await cq.message.edit_text(tr("demo.done"))
