"""In-memory Telegram Bot API emulation for tests (no network).

``FakeSession`` replaces aiogram's HTTP session: every API call is recorded
and answered with a plausible object. Tests can queue exceptions to simulate
flood control, network failures or users who blocked the bot.
"""

from __future__ import annotations

import datetime as dt
import itertools
from typing import Any

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    DeleteMessage,
    EditMessageReplyMarkup,
    EditMessageText,
    GetMe,
    SendMessage,
    SetMyCommands,
    TelegramMethod,
)
from aiogram.types import CallbackQuery, Chat, InlineKeyboardMarkup, Message, Update, User

BOT_ID = 999
BOT_USER = User(id=BOT_ID, is_bot=True, first_name="SmartDay", username="smartday_test_bot")


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod[Any]] = []
        self.fail_queue: list[Exception] = []
        self._ids = itertools.count(1000)

    async def close(self) -> None:
        return None

    async def stream_content(self, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        raise NotImplementedError
        yield b""  # pragma: no cover

    async def make_request(self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None) -> Any:
        if self.fail_queue and isinstance(method, SendMessage):
            raise self.fail_queue.pop(0)
        self.calls.append(method)
        now = dt.datetime.now(dt.UTC)
        if isinstance(method, (SendMessage, EditMessageText)):
            chat_id = int(method.chat_id) if method.chat_id is not None else 0
            msg_id = method.message_id if isinstance(method, EditMessageText) and method.message_id else next(self._ids)
            return Message(
                message_id=msg_id, date=now, chat=Chat(id=chat_id, type="private"), from_user=BOT_USER,
                text=method.text,
                reply_markup=method.reply_markup if isinstance(method.reply_markup, InlineKeyboardMarkup) else None,
            ).as_(bot)
        if isinstance(method, GetMe):
            return BOT_USER
        if isinstance(method, (AnswerCallbackQuery, DeleteMessage, EditMessageReplyMarkup, SetMyCommands)):
            return True
        return True

    # ------------------------------------------------------------ helpers
    def sent(self, chat_id: int | None = None) -> list[SendMessage]:
        return [c for c in self.calls if isinstance(c, SendMessage) and (chat_id is None or int(c.chat_id) == chat_id)]

    def texts(self, chat_id: int | None = None) -> list[str]:
        out = []
        for c in self.calls:
            if isinstance(c, (SendMessage, EditMessageText)) and (chat_id is None or int(c.chat_id or 0) == chat_id):
                out.append(c.text)
        return out

    def last_text(self) -> str:
        return self.texts()[-1]

    def last_markup(self, chat_id: int | None = None) -> Any:
        for c in reversed(self.calls):
            if isinstance(c, (SendMessage, EditMessageText)) and (chat_id is None or int(c.chat_id or 0) == chat_id):
                return c.reply_markup
        return None

    def alerts(self) -> list[str]:
        return [c.text or "" for c in self.calls if isinstance(c, AnswerCallbackQuery) and c.text]

    def clear(self) -> None:
        self.calls.clear()


def make_bot() -> tuple[Bot, FakeSession]:
    session = FakeSession()
    bot = Bot(token="123456:TEST-token-for-tests", session=session)
    bot._me = BOT_USER  # type: ignore[attr-defined]
    from smartday.bot.middlewares import install_request_middlewares

    install_request_middlewares(bot)  # same request pipeline as production
    return bot, session


_update_ids = itertools.count(1)
_message_ids = itertools.count(1)


def tg_user(user_id: int, lang: str = "uk", name: str = "Tester") -> User:
    return User(id=user_id, is_bot=False, first_name=name, language_code=lang)


def message_update(
    bot: Bot, user_id: int, text: str, lang: str = "uk", forward: bool = False, name: str = "Tester",
    voice_seconds: int | None = None,
) -> Update:
    data: dict[str, Any] = {
        "message_id": next(_message_ids),
        "date": dt.datetime.now(dt.UTC),
        "chat": {"id": user_id, "type": "private"},
        "from": tg_user(user_id, lang, name).model_dump(),
        "text": text,
    }
    if text.startswith("/"):
        cmd = text.split()[0]
        data["entities"] = [{"type": "bot_command", "offset": 0, "length": len(cmd)}]
    if voice_seconds is not None:  # a voice note instead of text
        del data["text"]
        data["voice"] = {"file_id": "voice-file", "file_unique_id": "vu", "duration": voice_seconds, "file_size": 9000}
    if forward:
        data["forward_origin"] = {"type": "hidden_user", "date": dt.datetime.now(dt.UTC), "sender_user_name": "Someone"}
    return Update.model_validate({"update_id": next(_update_ids), "message": data}, context={"bot": bot})


def callback_update(bot: Bot, user_id: int, data: str, lang: str = "uk", message_text: str = "…") -> Update:
    msg = {
        "message_id": next(_message_ids),
        "date": dt.datetime.now(dt.UTC),
        "chat": {"id": user_id, "type": "private"},
        "from": BOT_USER.model_dump(),
        "text": message_text,
    }
    cq = {
        "id": str(next(_update_ids)),
        "from": tg_user(user_id, lang).model_dump(),
        "chat_instance": "ci",
        "data": data,
        "message": msg,
    }
    return Update.model_validate({"update_id": next(_update_ids), "callback_query": cq}, context={"bot": bot})


def buttons(markup: Any) -> list[tuple[str, str]]:
    """Flatten an inline keyboard into (text, callback_data) pairs."""
    if markup is None or not hasattr(markup, "inline_keyboard"):
        return []
    return [(b.text, b.callback_data or "") for row in markup.inline_keyboard for b in row]


def find_button(markup: Any, text_part: str) -> str:
    for text, data in buttons(markup):
        if text_part in text:
            return data
    raise AssertionError(f"button containing {text_part!r} not found in {buttons(markup)}")


__all__ = ["CallbackQuery", "FakeSession", "callback_update", "find_button", "make_bot", "message_update"]
