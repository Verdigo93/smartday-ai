"""Notes."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.bot import views
from smartday.bot.callbacks import NoteCb
from smartday.bot.states import Form
from smartday.db.models import User
from smartday.i18n import Translator, esc
from smartday.parsing.recurrence import local_now, to_local
from smartday.services.notes import NoteService

router = Router(name="notes")


@router.callback_query(NoteCb.filter(F.a == "open"))
async def open_note(cq: CallbackQuery, callback_data: NoteCb, session: AsyncSession, user: User, tr: Translator) -> None:
    note = await NoteService(session, user).get(callback_data.id)
    date = tr.when(to_local(note.created_at, user.timezone), local_now(user.timezone))
    body = note.text if len(note.text) <= 3500 else note.text[:3500] + "…"
    text = tr("notes.card", date=date, text=esc(body))
    await views.show(cq, (text, K.note_card(tr, note.id, callback_data.page)))


@router.callback_query(NoteCb.filter(F.a == "del"))
async def ask_delete(cq: CallbackQuery, callback_data: NoteCb, tr: Translator) -> None:
    await views.show(
        cq,
        (
            tr("notes.confirm_delete"),
            K.confirm(tr, NoteCb(a="delok", id=callback_data.id), NoteCb(a="open", id=callback_data.id, page=callback_data.page)),
        ),
    )


@router.callback_query(NoteCb.filter(F.a == "delok"))
async def delete(cq: CallbackQuery, callback_data: NoteCb, session: AsyncSession, user: User, tr: Translator) -> None:
    await NoteService(session, user).delete(callback_data.id)
    text, markup = await views.notes(session, user, tr)
    await views.show(cq, (tr("deleted") + "\n\n" + text, K.kb([[K.btn(tr("btn.undo"), K.UndoCb())], *markup.inline_keyboard])))


@router.callback_query(NoteCb.filter(F.a == "new"))
async def ask_new(cq: CallbackQuery, tr: Translator, state: FSMContext) -> None:
    await state.set_state(Form.note_text)
    await views.show(cq, (tr("notes.ask"), K.cancel_only(tr)))


@router.message(Form.note_text, F.text)
async def create(message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await NoteService(session, user).create(message.text or "")
    await state.clear()
    await message.answer(tr("notes.saved"), reply_markup=K.created(tr))
