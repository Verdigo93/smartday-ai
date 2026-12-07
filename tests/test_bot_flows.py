"""End-to-end flows through the real aiogram Dispatcher with an emulated Telegram API."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from smartday.bot.callbacks import CalCb, ItemCb, ListCb, QuickCb, RemCb, TaskCb
from smartday.db.models import ListItem, Note, Reminder, Task, User
from smartday.i18n import t
from tests.conftest import BotHarness
from tests.fake_telegram import buttons, find_button

ALICE, BOB, EVE = 101, 202, 303


async def onboard(h: BotHarness, uid: int, lang: str = "uk", clear: bool = True) -> None:
    # buttons are looked up in this user's own chat, so several users can be onboarded at the same time
    await h.send(uid, "/start", lang=lang)
    await h.press(uid, find_button(h.fake.last_markup(uid), "Українська" if lang == "uk" else "English"))
    await h.press(uid, find_button(h.fake.last_markup(uid), "Kyiv"))
    if clear:  # clearing is shared by all chats, so parallel callers must not do it
        h.fake.clear()


async def count(h: BotHarness, model, **where) -> int:  # type: ignore[no-untyped-def]
    async with _sm(h)() as s:
        q = select(func.count()).select_from(model)
        for k, v in where.items():
            q = q.where(getattr(model, k) == v)
        return int((await s.execute(q)).scalar_one())


def _sm(h: BotHarness):  # type: ignore[no-untyped-def]
    from smartday.bot.middlewares import DbSessionMiddleware

    for m in h.dp.update.outer_middleware:
        if isinstance(m, DbSessionMiddleware):
            return m.sessionmaker
    raise AssertionError


async def get_user(h: BotHarness, uid: int) -> User:
    async with _sm(h)() as s:
        u = await s.get(User, uid)
        assert u is not None
        return u


# ------------------------------------------------------------------ onboarding & language
async def test_onboarding_flow(harness: BotHarness) -> None:
    await harness.send(ALICE, "/start", lang="en")
    assert "SmartDay AI" in harness.fake.last_text()
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "Українська"))
    assert "часовий пояс" in harness.fake.last_text()
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "Kyiv"))
    texts = harness.fake.texts(ALICE)
    assert any("Готово! Ось що я вмію" in x for x in texts)
    user = await get_user(harness, ALICE)
    assert user.onboarded and user.language == "uk" and user.timezone == "Europe/Kyiv"


async def test_manual_timezone_and_bad_input(harness: BotHarness) -> None:
    await harness.send(ALICE, "/start", lang="en")
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "English"))
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "Enter manually"))
    await harness.send(ALICE, "Mars/Olympus")
    assert "don't recognise" in harness.fake.last_text()
    await harness.send(ALICE, "-5")
    assert (await get_user(harness, ALICE)).timezone == "Etc/GMT+5"


async def test_language_switch(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await harness.send(ALICE, "/settings")
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "Мова"))
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "English"))
    assert (await get_user(harness, ALICE)).language == "en"
    await harness.send(ALICE, "/tasks")
    assert "Tasks" in harness.fake.last_text()


# ------------------------------------------------------------------ tasks & reminders
async def test_quick_add_with_time_creates_task_and_reminder(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await harness.send(ALICE, "завтра о 10 подзвонити клієнту")
    assert "Подзвонити клієнту" in harness.fake.last_text()
    assert "завтра о 10:00" in harness.fake.last_text()
    assert await count(harness, Task, user_id=ALICE) == 1
    assert await count(harness, Reminder, user_id=ALICE, status="active") == 1


async def test_remind_prefix_creates_only_reminder(harness: BotHarness) -> None:
    await onboard(harness, ALICE, lang="en")
    await harness.send(ALICE, "Remind me tomorrow at 10 AM to call my client.")
    assert "I'll remind you tomorrow at 10:00" in harness.fake.last_text()
    assert await count(harness, Task) == 0
    assert await count(harness, Reminder, user_id=ALICE) == 1


async def test_text_without_date_offers_choices(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await harness.send(ALICE, "купити подарунок")
    labels = [b[0] for b in buttons(harness.fake.last_markup())]
    assert any("Завдання" in b for b in labels) and any("Нотатка" in b for b in labels)
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "Нотатка"))
    assert await count(harness, Note, user_id=ALICE) == 1


async def test_forwarded_message_becomes_task(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await harness.send(ALICE, "Не забудь відправити договір", forward=True)
    assert "Переслане" in harness.fake.last_text()
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "Завдання"))
    assert await count(harness, Task, user_id=ALICE) == 1


async def test_ambiguous_time_asks_user(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await harness.send(ALICE, "завтра о 5 зустріч")
    assert "Уточніть час" in harness.fake.last_text()
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "17:00"))
    assert "17:00" in harness.fake.last_text()
    assert await count(harness, Reminder, user_id=ALICE) == 1


async def test_past_time_is_rejected_politely(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await harness.send(ALICE, "1.1.2020 о 10:00 старе")
    assert "уже минув" in harness.fake.last_text()
    assert await count(harness, Task) == 0


async def test_reminder_buttons(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await harness.send(ALICE, "нагадай завтра о 10 вода")
    async with _sm(harness)() as s:
        rid = (await s.execute(select(Reminder.id))).scalar_one()
    await harness.press(ALICE, RemCb(a="s15", id=rid).pack())
    assert "Відкладено" in harness.fake.last_text()
    await harness.press(ALICE, RemCb(a="done", id=rid).pack())
    assert "Виконано" in harness.fake.last_text()
    async with _sm(harness)() as s:
        assert (await s.get(Reminder, rid)).status == "done"  # type: ignore[union-attr]


async def test_task_card_actions_and_undo(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await harness.press(ALICE, QuickCb(a="newtask").pack())
    await harness.send(ALICE, "Підготувати звіт")
    async with _sm(harness)() as s:
        tid = (await s.execute(select(Task.id))).scalar_one()
    await harness.press(ALICE, TaskCb(a="setprio", id=tid, v="3").pack())
    await harness.press(ALICE, TaskCb(a="setcat", id=tid, v="work").pack())
    assert "Робота" in harness.fake.last_text() and "Високий" in harness.fake.last_text()
    await harness.press(ALICE, TaskCb(a="done", id=tid).pack())
    assert "Виконано" in harness.fake.last_text()
    await harness.send(ALICE, "/undo")
    assert "Скасовано" in harness.fake.last_text()
    async with _sm(harness)() as s:
        assert not (await s.get(Task, tid)).done  # type: ignore[union-attr]


async def test_calendar_sets_task_date(harness: BotHarness) -> None:
    import datetime as dt

    await onboard(harness, ALICE)
    await harness.send(ALICE, "/tasks")
    await harness.press(ALICE, QuickCb(a="newtask").pack())
    await harness.send(ALICE, "Купити квитки")
    async with _sm(harness)() as s:
        tid = (await s.execute(select(Task.id))).scalar_one()
    await harness.press(ALICE, TaskCb(a="date", id=tid).pack())
    day = dt.date.today() + dt.timedelta(days=3)
    if day.month != dt.date.today().month:
        await harness.press(ALICE, find_button(harness.fake.last_markup(), "▶️"))
    await harness.press(ALICE, CalCb(a="day", y=day.year, m=day.month, d=day.day).pack())
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "18:00"))
    assert "18:00" in harness.fake.last_text()
    assert await count(harness, Reminder, task_id=tid, status="active") == 1


# ------------------------------------------------------------------ lists & isolation via UI
async def test_shared_list_flow_and_notifications(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await onboard(harness, BOB)
    await harness.send(ALICE, "/lists")
    lst_cb = find_button(harness.fake.last_markup(), "Покупки")
    await harness.press(ALICE, lst_cb)
    list_id = ListCb.unpack(lst_cb).id
    await harness.press(ALICE, ListCb(a="share", id=list_id).pack())
    link = next(x for x in harness.fake.texts(ALICE) if "start=join_" in x)
    token = link.split("start=join_")[1].split()[0]

    await harness.send(BOB, f"/start join_{token}")
    assert any("приєдналися" in x for x in harness.fake.texts(BOB))
    assert any("Новий учасник" in x for x in harness.fake.texts(ALICE))

    harness.fake.clear()
    await harness.press(BOB, ListCb(a="add", id=list_id).pack())
    await harness.send(BOB, "молоко, яйця")
    assert any("Молоко" in x for x in harness.fake.texts(ALICE))  # Alice notified
    assert await count(harness, ListItem, list_id=list_id) == 2


async def test_stranger_cannot_use_foreign_ids(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await onboard(harness, EVE)
    await harness.send(ALICE, "Секретне завдання")
    await harness.press(ALICE, find_button(harness.fake.last_markup(), "Завдання"))
    await harness.send(ALICE, "/lists")
    lst_cb = find_button(harness.fake.last_markup(), "Покупки")
    list_id = ListCb.unpack(lst_cb).id
    await harness.press(ALICE, ListCb(a="add", id=list_id).pack())
    await harness.send(ALICE, "хліб")
    async with _sm(harness)() as s:
        tid = (await s.execute(select(Task.id))).scalar_one()
        item_id = (await s.execute(select(ListItem.id))).scalar_one()

    harness.fake.clear()
    # Eve forges callback data with Alice's ids
    for data in (
        TaskCb(a="open", id=tid).pack(),
        TaskCb(a="delok", id=tid).pack(),
        TaskCb(a="done", id=tid).pack(),
        ListCb(a="open", id=list_id).pack(),
        ListCb(a="delok", id=list_id).pack(),
        ListCb(a="share", id=list_id).pack(),
        ItemCb(a="tog", id=item_id, lid=list_id).pack(),
    ):
        await harness.press(EVE, data)
    alerts = harness.fake.alerts()
    assert len(alerts) == 7 and all("Не знайдено" in a for a in alerts)
    assert not any("Секретне" in x for x in harness.fake.texts())
    assert await count(harness, Task, user_id=ALICE, done=False) == 1
    assert await count(harness, ListItem, checked=False) == 1


# ------------------------------------------------------------------ robustness
async def test_unknown_command_and_garbage(harness: BotHarness) -> None:
    await onboard(harness, ALICE)
    await harness.send(ALICE, "/foobar")
    assert "довідка" in harness.fake.last_text().lower()
    await harness.press(ALICE, "garbage-callback")  # unknown callback is ignored, no crash
    await harness.press(ALICE, "t:open:notanumber")  # malformed callback data
    await harness.send(ALICE, "32.13 о 25:99 щось")
    assert harness.fake.calls  # bot answered something, no exception escaped


async def test_rate_limit(harness: BotHarness) -> None:
    from smartday.bot.middlewares import RateLimitMiddleware

    for m in harness.dp.update.outer_middleware:
        if isinstance(m, RateLimitMiddleware):
            m.per_minute = 5
    await onboard(harness, ALICE)
    for i in range(12):
        await harness.send(ALICE, f"нотатка {i}")
    warnings = [x for x in harness.fake.texts(ALICE) if "Забагато" in x]
    assert len(warnings) == 1


async def test_parallel_users(harness: BotHarness) -> None:
    import asyncio

    users = list(range(500, 520))
    await asyncio.gather(*(onboard(harness, u, clear=False) for u in users))
    await asyncio.gather(*(harness.send(u, f"завтра о 9 справа {u}") for u in users))
    for u in users:
        assert await count(harness, Task, user_id=u) == 1


@pytest.mark.parametrize("lang", ["uk", "en"])
async def test_every_main_menu_section_renders(harness: BotHarness, lang: str) -> None:
    await onboard(harness, ALICE, lang=lang)
    for section in ("day", "tasks", "rems", "lists", "notes", "set"):
        harness.fake.clear()
        await harness.send(ALICE, t(lang, f"menu.{section}"))
        assert harness.fake.calls, section
