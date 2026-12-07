"""Free text and forwarded messages -> task / reminder / note / list item.

Registered LAST so that commands, menu buttons and dialog states win.
"""

from __future__ import annotations

import datetime as dt
import io
import logging

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.ai import quota
from smartday.ai.providers import AIError, AIProvider
from smartday.ai.speech import Transcriber
from smartday.bot import assistant, smart, views
from smartday.bot import keyboards as K
from smartday.bot.callbacks import QuickCb, VoiceCb
from smartday.bot.handlers.lists import add_to_list
from smartday.config import Settings
from smartday.db.models import User
from smartday.i18n import Translator, esc
from smartday.services import metrics
from smartday.services.lists import ListService
from smartday.services.notes import NoteService

router = Router(name="quick")
log = logging.getLogger(__name__)

TELEGRAM_DOWNLOAD_LIMIT = 20 * 1024 * 1024  # Bot API getFile limit
MAX_VOICE_TEXT = 1000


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


def _author(message: Message, tr: Translator) -> str:
    return message.from_user.full_name if message.from_user else tr("lists.someone")


@router.message(StateFilter(None), F.text, ~F.text.startswith("/"))
async def free_text(
    message: Message, bot: Bot, session: AsyncSession, user: User, tr: Translator, state: FSMContext,
    ai_provider: AIProvider | None, settings: Settings,
) -> None:
    await assistant.handle_text(
        message, bot, session, user, tr, state, ai_provider, settings, message.text or "", _author(message, tr)
    )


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


# ------------------------------------------------------------------ voice
async def download(bot: Bot, file_id: str) -> bytes:
    buf = io.BytesIO()
    await bot.download(file_id, destination=buf)
    return buf.getvalue()


@router.message(F.voice | F.audio | F.video_note)
async def voice(
    message: Message, bot: Bot, session: AsyncSession, user: User, tr: Translator, state: FSMContext,
    transcriber: Transcriber | None, settings: Settings,
) -> None:
    media = message.voice or message.audio or message.video_note
    if transcriber is None or media is None:
        await message.answer(tr("voice.off"))
        return
    if (media.duration or 0) > settings.voice_max_seconds or (media.file_size or 0) > TELEGRAM_DOWNLOAD_LIMIT:
        await message.answer(tr("voice.too_long", max=settings.voice_max_seconds))
        return
    if not await quota.try_consume(session, user, settings.ai_daily_limit):
        await message.answer(tr("ai.limit_voice"))
        return
    await metrics.incr(session, metrics.VOICE)
    if message.voice:
        filename = "voice.ogg"
    elif message.video_note:
        filename = "note.mp4"
    else:
        filename = getattr(media, "file_name", None) or "audio.mp3"
    try:
        text = await transcriber.transcribe(await download(bot, media.file_id), filename)
    except AIError as e:
        log.warning("transcription failed: %s", e)
        text = ""
    except Exception as e:  # network errors while downloading from Telegram
        log.warning("voice download failed (%s)", type(e).__name__)
        text = ""
    text = text.strip()[:MAX_VOICE_TEXT]
    if not text:
        await message.answer(tr("voice.failed"))
        return
    # Show what was recognised and act only after the user confirms.
    await state.set_state(None)
    await state.set_data({"voice": text, "pending": text})
    await message.answer(
        tr("voice.heard", text=esc(text)),
        reply_markup=K.kb([
            [K.btn(tr("btn.run"), VoiceCb(a="run"), "success"), K.btn(tr("btn.as_note"), QuickCb(a="note"))],
            [K.btn(tr("btn.cancel"), QuickCb(a="cancel"))],
        ]),
    )


@router.callback_query(VoiceCb.filter(F.a == "run"))
async def voice_run(
    cq: CallbackQuery, bot: Bot, session: AsyncSession, user: User, tr: Translator, state: FSMContext,
    ai_provider: AIProvider | None, settings: Settings,
) -> None:
    text = (await state.get_data()).get("voice")
    await cq.answer()
    if not isinstance(cq.message, Message):
        return
    if not text:
        await cq.message.edit_reply_markup(reply_markup=None)
        return
    await state.set_data({})
    await cq.message.edit_text("🎙 <i>" + esc(text) + "</i>")
    await assistant.handle_text(cq.message, bot, session, user, tr, state, ai_provider, settings, text, cq.from_user.full_name)


@router.message()
async def fallback(message: Message, tr: Translator, state: FSMContext) -> None:
    if await state.get_state() is not None:
        await message.answer(tr("err.text_only"))
        return
    await message.answer(tr("help"), reply_markup=K.main_menu(tr))
