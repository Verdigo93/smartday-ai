"""Demo mode: realistic sample data for a public demo bot, and its cleanup.

Enabled with ``DEMO_MODE=true``. ``/demo`` replaces the user's own records with
a sample week (including completed tasks in the past, so /stats and the digests
have something to show). Every demo account is erased ``DEMO_TTL_HOURS`` after
it was created; the user can simply /start again.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.db.models import ListItem, ListMember, Note, Reminder, Task, UndoEntry, User, UserList
from smartday.parsing.recurrence import RuleSpec, build_rule, local_now, next_run_utc, to_utc
from smartday.services import account, metrics

# title, category, priority, day offset (None = no date), time ("" = all day), done
_TASKS: dict[str, list[tuple[str, str, int, int | None, str, bool]]] = {
    "uk": [
        ("Підготувати звіт для клієнта", "work", 3, 0, "11:00", False),
        ("Зателефонувати в банк", "personal", 2, 0, "15:30", False),
        ("Пробіжка в парку", "health", 2, 0, "07:30", True),
        ("Оплатити інтернет", "home", 3, -1, "", False),
        ("Зустріч з командою", "work", 2, 1, "10:00", False),
        ("Записатися до стоматолога", "health", 2, 2, "", False),
        ("Прочитати розділ книги", "study", 1, None, "", False),
    ],
    "en": [
        ("Prepare the client report", "work", 3, 0, "11:00", False),
        ("Call the bank", "personal", 2, 0, "15:30", False),
        ("Morning run in the park", "health", 2, 0, "07:30", True),
        ("Pay the internet bill", "home", 3, -1, "", False),
        ("Team meeting", "work", 2, 1, "10:00", False),
        ("Book a dentist appointment", "health", 2, 2, "", False),
        ("Read a chapter of the book", "study", 1, None, "", False),
    ],
    "ru": [
        ("Подготовить отчёт для клиента", "work", 3, 0, "11:00", False),
        ("Позвонить в банк", "personal", 2, 0, "15:30", False),
        ("Пробежка в парке", "health", 2, 0, "07:30", True),
        ("Оплатить интернет", "home", 3, -1, "", False),
        ("Встреча с командой", "work", 2, 1, "10:00", False),
        ("Записаться к стоматологу", "health", 2, 2, "", False),
        ("Прочитать главу книги", "study", 1, None, "", False),
    ],
}
# finished in the previous days (for stats and the streak): title, category, days ago
_HISTORY: dict[str, list[tuple[str, str, int]]] = {
    "uk": [("Відправити рахунок", "work", 1), ("Купити подарунок мамі", "personal", 1),
           ("Прибрати на балконі", "home", 2), ("Спортзал", "health", 3), ("Оновити резюме", "work", 4)],
    "en": [("Send the invoice", "work", 1), ("Buy a gift for mom", "personal", 1),
           ("Tidy up the balcony", "home", 2), ("Gym", "health", 3), ("Update my CV", "work", 4)],
    "ru": [("Отправить счёт", "work", 1), ("Купить подарок маме", "personal", 1),
           ("Убрать на балконе", "home", 2), ("Спортзал", "health", 3), ("Обновить резюме", "work", 4)],
}
# text, day offset, time, weekly on weekday (None = one-off)
_REMINDERS: dict[str, list[tuple[str, int, str, str | None]]] = {
    "uk": [("Випити воду 💧", 0, "16:00", None), ("Забрати посилку", 1, "18:00", None),
           ("Планування тижня", 0, "09:00", "MO")],
    "en": [("Drink some water 💧", 0, "16:00", None), ("Pick up the parcel", 1, "18:00", None),
           ("Plan the week", 0, "09:00", "MO")],
    "ru": [("Выпить воды 💧", 0, "16:00", None), ("Забрать посылку", 1, "18:00", None),
           ("Планирование недели", 0, "09:00", "MO")],
}
_NOTES = {
    "uk": ["Ідея для подарунка: навушники з шумозаглушенням", "Wi-Fi у коворкінгу: Cowork_5G",
           "Книги на потім: «Атомні звички», «Глибока робота»"],
    "en": ["Gift idea: noise-cancelling headphones", "Coworking Wi-Fi: Cowork_5G",
           "Books for later: Atomic Habits, Deep Work"],
    "ru": ["Идея подарка: наушники с шумоподавлением", "Wi-Fi в коворкинге: Cowork_5G",
           "Книги на потом: «Атомные привычки», «В работу с головой»"],
}
_LIST = {
    "uk": ("🛒 Покупки", ["Молоко", "Хліб", "Яйця", "Яблука", "Кава"]),
    "en": ("🛒 Shopping", ["Milk", "Bread", "Eggs", "Apples", "Coffee"]),
    "ru": ("🛒 Покупки", ["Молоко", "Хлеб", "Яйца", "Яблоки", "Кофе"]),
}


async def has_data(session: AsyncSession, user: User) -> bool:
    return (await account.counts(session, user)).total > 0


async def wipe_records(session: AsyncSession, user_id: int) -> None:
    """Remove the user's records but keep the account and its settings."""
    for model in (Reminder, Task, Note, UndoEntry):
        await session.execute(delete(model).where(model.user_id == user_id))
    await session.execute(delete(ListMember).where(ListMember.user_id == user_id))
    await session.execute(delete(UserList).where(UserList.owner_id == user_id))


async def seed(session: AsyncSession, user: User, now: dt.datetime | None = None) -> None:
    now = now or dt.datetime.now(dt.UTC)
    lang = user.language if user.language in _TASKS else "en"
    tz = user.timezone
    today = local_now(tz, now).date()
    await wipe_records(session, user.id)

    def at(offset: int, hhmm: str) -> dt.datetime:
        t = dt.time.fromisoformat(hhmm) if hhmm else dt.time()
        return to_utc(dt.datetime.combine(today + dt.timedelta(days=offset), t), tz)

    for title, cat, prio, off, hhmm, done in _TASKS[lang]:
        due = at(off, hhmm) if off is not None else None
        session.add(Task(
            user_id=user.id, title=title, category=cat, priority=prio, due_at=due, all_day=bool(off is not None and not hhmm),
            done=done, done_at=min(now, due or now) if done else None, created_at=now - dt.timedelta(days=2),
        ))
    for title, cat, ago in _HISTORY[lang]:
        when = at(-ago, "18:00")
        session.add(Task(user_id=user.id, title=title, category=cat, due_at=when, done=True, done_at=when,
                         created_at=when - dt.timedelta(days=1)))

    for text, off, hhmm, weekly_on in _REMINDERS[lang]:
        run = at(off, hhmm)
        rule = None
        if weekly_on:
            start = dt.datetime.combine(today, dt.time.fromisoformat(hhmm))
            rule = build_rule(RuleSpec("WEEKLY", byday=(weekly_on,)), start)
            run = next_run_utc(rule, tz, now) or run
        if run <= now:
            run = at(off + 1, hhmm)
        session.add(Reminder(user_id=user.id, text=text, rrule=rule, next_run_at=run))

    for i, text in enumerate(_NOTES[lang]):
        session.add(Note(user_id=user.id, text=text, created_at=now - dt.timedelta(hours=5 * (i + 1))))

    title, items = _LIST[lang]
    lst = UserList(owner_id=user.id, title=title)
    session.add(lst)
    await session.flush()
    session.add(ListMember(list_id=lst.id, user_id=user.id, role="owner"))
    for i, item in enumerate(items):
        session.add(ListItem(list_id=lst.id, text=item, checked=i < 2, added_by=user.id))
    await session.flush()
    await metrics.incr(session, metrics.DEMO_SEEDED, now=now)


async def purge_expired(session: AsyncSession, ttl_hours: int, now: dt.datetime | None = None, limit: int = 200) -> int:
    """Erase demo accounts older than the TTL. Returns how many were erased."""
    now = now or dt.datetime.now(dt.UTC)
    cutoff = now - dt.timedelta(hours=ttl_hours)
    ids = list((await session.execute(select(User.id).where(User.created_at < cutoff).limit(limit))).scalars())
    for uid in ids:
        await account.delete_everything(session, uid, now, count_metric=False)
    await metrics.incr(session, metrics.DEMO_PURGED, len(ids), now=now)
    return len(ids)
