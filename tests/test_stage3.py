"""Stage 3: digests, statistics, export, data deletion, admin panel, demo mode, monitoring."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import zipfile

import pytest
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendDocument, SendMessage
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.bot import app, reports
from smartday.bot.callbacks import AdminCb, DataCb, DemoCb, DigCb, StatsCb
from smartday.bot.middlewares import ErrorReplyMiddleware, event_place
from smartday.config import Settings
from smartday.db.models import (
    ErrorEvent, FsmRecord, Heartbeat, ListItem, ListMember, Metric, Note, Reminder, Task, User, UserList,
)
from smartday.i18n import Translator
from smartday.parsing.recurrence import RuleSpec, build_rule, to_utc
from smartday.services import account, admin, demo, digests, metrics, stats
from smartday.services.tasks import TaskService
from smartday.services.users import set_timezone
from smartday.worker.digests import DigestScheduler
from smartday.worker.runner import Worker
from smartday.worker.sender import RateLimiter
from tests.conftest import BotHarness, create_user, detach_routers
from tests.fake_telegram import buttons, make_bot, message_update

KYIV = "Europe/Kyiv"
MON = dt.date(2026, 12, 7)  # a Monday
DAY = dt.timedelta(days=1)


def at(d: dt.date, hh: int, mm: int = 0, tz: str = KYIV) -> dt.datetime:
    return to_utc(dt.datetime.combine(d, dt.time(hh, mm)), tz)


async def no_sleep(_s: float) -> None:
    return None


def digest_worker(sm: async_sessionmaker[AsyncSession], settings: Settings):  # type: ignore[no-untyped-def]
    bot, fake = make_bot()
    return DigestScheduler(sm, bot, settings, RateLimiter(1000, 0, sleep=no_sleep)), fake


async def add_user(sm: async_sessionmaker[AsyncSession], uid: int = 1, *, active: dt.datetime | None = None,
                   lang: str = "uk", **fields: object) -> None:
    async with sm() as s, s.begin():
        u = await create_user(s, uid, lang=lang)
        u.morning_at, u.evening_at = dt.time(8), dt.time(21)
        u.created_at = u.last_active_at = active or at(MON, 7)
        for k, v in fields.items():
            setattr(u, k, v)


async def add_task(sm: async_sessionmaker[AsyncSession], uid: int, title: str, *, due: dt.datetime | None = None,
                   done_at: dt.datetime | None = None, created: dt.datetime | None = None, cat: str = "other",
                   all_day: bool = False) -> None:
    async with sm() as s, s.begin():
        s.add(Task(user_id=uid, title=title, category=cat, due_at=due, all_day=all_day, done=done_at is not None,
                   done_at=done_at, created_at=created or at(MON, 9)))


async def get_user(sm: async_sessionmaker[AsyncSession], uid: int = 1) -> User | None:
    async with sm() as s:
        return await s.get(User, uid)


# ====================================================================== scheduling
def test_next_fire_daily_weekly_and_off() -> None:
    u = User(id=1, timezone=KYIV, morning_at=dt.time(8), evening_at=dt.time(21), weekly_digest=True)
    assert digests.next_fire(u, "morning", at(MON, 7)) == at(MON, 8)
    assert digests.next_fire(u, "morning", at(MON, 8)) == at(MON + DAY, 8)  # strictly after now
    assert digests.next_fire(u, "evening", at(MON, 7)) == at(MON, 21)
    assert digests.next_fire(u, "weekly", at(MON, 7)) == at(MON + 6 * DAY, 21)  # Sunday, evening time
    assert digests.next_fire(u, "weekly", at(MON + 6 * DAY, 21)) == at(MON + 13 * DAY, 21)
    u.evening_at = None
    assert digests.next_fire(u, "evening", at(MON, 7)) is None
    assert digests.next_fire(u, "weekly", at(MON, 7)) == at(MON + 6 * DAY, 19)  # fallback time
    u.weekly_digest = False
    assert digests.next_fire(u, "weekly", at(MON, 7)) is None


def test_next_fire_keeps_local_time_across_dst() -> None:
    u = User(id=1, timezone=KYIV, morning_at=dt.time(8), evening_at=None, weekly_digest=False)
    before = dt.date(2026, 3, 28)  # clocks go forward on 29 March in Kyiv
    first = digests.next_fire(u, "morning", at(before, 7))
    second = digests.next_fire(u, "morning", first)  # type: ignore[arg-type]
    assert first == dt.datetime(2026, 3, 28, 6, tzinfo=dt.UTC)
    assert second == dt.datetime(2026, 3, 29, 5, tzinfo=dt.UTC)  # still 08:00 on the wall clock


def test_timezone_change_reschedules_digests() -> None:
    u = User(id=1, timezone=KYIV, morning_at=dt.time(8), evening_at=dt.time(21), weekly_digest=True)
    digests.reschedule(u, at(MON, 7))
    kyiv_morning = u.next_morning_at
    set_timezone(u, "America/New_York")
    assert u.next_morning_at != kyiv_morning
    assert u.next_morning_at is not None and u.next_morning_at.astimezone(
        __import__("zoneinfo").ZoneInfo("America/New_York")).hour == 8


# ====================================================================== digest worker
async def test_morning_digest_content_sent_once(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    await add_user(sessionmaker)
    await add_task(sessionmaker, 1, "Звіт для клієнта", due=at(MON, 11))
    await add_task(sessionmaker, 1, "Оплатити інтернет", due=at(MON - 2 * DAY, 0), all_day=True)
    await add_task(sessionmaker, 1, "Чужий день", due=at(MON + DAY, 11))
    async with sessionmaker() as s, s.begin():
        s.add(Reminder(user_id=1, text="Випити воду", next_run_at=at(MON, 16)))
    w, fake = digest_worker(sessionmaker, settings)

    assert (await w.tick(at(MON, 7))).sent == 0  # initialises the schedule only
    st = await w.tick(at(MON, 8, 1))
    assert st.sent == 1
    text = fake.sent(1)[0].text
    assert "Доброго ранку" in text and "Звіт для клієнта" in text and "11:00" in text
    assert "Прострочено" in text and "Оплатити інтернет" in text
    assert "Випити воду" in text and "16:00" in text
    assert "Чужий день" not in text
    assert any(cb.startswith("n:day") for _, cb in buttons(fake.sent(1)[0].reply_markup))

    assert (await w.tick(at(MON, 8, 2))).sent == 0  # no duplicate
    u = await get_user(sessionmaker)
    assert u is not None and u.next_morning_at == at(MON + DAY, 8)


async def test_evening_summary_and_empty_days(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    await add_user(sessionmaker, 1)
    await add_user(sessionmaker, 2)  # no tasks at all: no digest
    await add_task(sessionmaker, 1, "Зроблене", due=at(MON, 10), done_at=at(MON, 12))
    await add_task(sessionmaker, 1, "Не встиг", due=at(MON, 15))
    await add_task(sessionmaker, 1, "Завтрашнє", due=at(MON + DAY, 9))
    w, fake = digest_worker(sessionmaker, settings)
    await w.tick(at(MON, 20))
    st = await w.tick(at(MON, 21, 1))
    assert st.sent == 1 and st.empty == 1
    text = fake.sent(1)[0].text
    assert "Підсумок дня" in text and "<b>1</b>" in text and "Не встиг" in text and "На завтра заплановано: 1" in text
    assert fake.sent(2) == []


async def test_digest_quiet_hours_late_dormant_and_off(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    await add_user(sessionmaker, 1, quiet_start=dt.time(22), quiet_end=dt.time(9))  # morning 08:00 is quiet
    await add_user(sessionmaker, 2, active=at(MON, 7) - 20 * DAY)  # inactive for 20 days
    await add_user(sessionmaker, 3)
    await add_user(sessionmaker, 4)
    for uid in (1, 2, 3, 4):
        await add_task(sessionmaker, uid, f"Task {uid}", due=at(MON, 12))
    w, fake = digest_worker(sessionmaker, settings)
    await w.tick(at(MON, 7))
    async with sessionmaker() as s, s.begin():
        (await s.get(User, 4)).morning_at = None  # type: ignore[union-attr]  # turned off after scheduling

    st = await w.tick(at(MON, 8, 1))
    assert st.postponed == 1 and st.skipped == 1 and st.sent == 1  # user 3 only
    assert [m.chat_id for m in fake.sent()] == [3]
    assert (await get_user(sessionmaker, 1)).next_morning_at == at(MON, 9)  # type: ignore[union-attr]
    assert (await get_user(sessionmaker, 4)).next_morning_at is None  # type: ignore[union-attr]

    assert (await w.tick(at(MON, 9, 1))).sent == 1  # quiet hours over
    assert fake.sent(1) and "Task 1" in fake.sent(1)[0].text

    # worker was down for hours: the morning plan is not sent at lunchtime
    async with sessionmaker() as s, s.begin():
        (await s.get(User, 3)).next_morning_at = at(MON + DAY, 8)  # type: ignore[union-attr]
    fake.clear()
    st = await w.tick(at(MON + DAY, 12))
    assert fake.sent(3) == [] and (await get_user(sessionmaker, 3)).next_morning_at == at(MON + 2 * DAY, 8)  # type: ignore[union-attr]


async def test_digest_to_blocked_user_marks_blocked(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    await add_user(sessionmaker)
    await add_task(sessionmaker, 1, "Task", due=at(MON, 12))
    w, fake = digest_worker(sessionmaker, settings)
    await w.tick(at(MON, 7))
    fake.fail_queue.append(TelegramForbiddenError(method=SendMessage(chat_id=1, text="x"), message="bot was blocked"))
    await w.tick(at(MON, 8, 1))
    assert (await get_user(sessionmaker)).is_blocked  # type: ignore[union-attr]


async def test_weekly_digest_on_sunday(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    await add_user(sessionmaker, evening_at=None)
    await add_task(sessionmaker, 1, "Done on Tuesday", due=at(MON + DAY, 10), done_at=at(MON + DAY, 11), cat="work")
    w, fake = digest_worker(sessionmaker, settings)
    await w.tick(at(MON, 7))
    sunday = MON + 6 * DAY
    assert (await w.tick(at(sunday, 18, 59))).sent == 0
    assert (await w.tick(at(sunday, 19, 1))).sent == 1
    text = fake.sent(1)[-1].text
    assert "Ваш тиждень" in text and "Виконано: <b>1</b>" in text and "Робота" in text


# ====================================================================== statistics
async def test_week_stats_numbers_and_rendering(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    await add_user(sessionmaker, created_at=at(MON, 7) - 21 * DAY)
    thu = MON + 3 * DAY
    await add_task(sessionmaker, 1, "A", done_at=at(MON + DAY, 10), cat="work")
    await add_task(sessionmaker, 1, "B", done_at=at(MON + 2 * DAY, 10), cat="home")
    await add_task(sessionmaker, 1, "C", due=at(thu, 18))
    await add_task(sessionmaker, 1, "D", due=at(MON + 4 * DAY, 10), done_at=at(thu, 9), cat="work")
    await add_task(sessionmaker, 1, "F", due=at(MON, 10))  # overdue now
    await add_task(sessionmaker, 1, "E", done_at=at(MON - DAY, 10), created=at(MON - 3 * DAY, 9))  # last week
    async with sessionmaker() as s, s.begin():
        s.add(Note(user_id=1, text="n", created_at=at(MON + 2 * DAY, 9)))
    async with sessionmaker() as s:
        user = await s.get(User, 1)
        assert user is not None
        st = await stats.week_stats(s, user, MON, at(thu, 12))
        assert (st.created, st.completed, st.planned, st.planned_done) == (5, 3, 3, 1)
        assert st.per_day == [0, 1, 1, 1, 0, 0, 0]
        assert st.top_categories[0] == ("work", 2)
        assert (st.prev_completed, st.overdue_now, st.notes, st.streak) == (1, 1, 1, 3)
        body = "\n".join(reports.week_body(Translator("uk"), st))
        assert "↑2" in body and "Серія: 3" in body and "Прострочено зараз: 1" in body

        text, kb = await reports.stats_screen(s, user, Translator("en"), 0, at(thu, 12))
        cbs = [cb for _, cb in buttons(kb)]
        assert "Statistics" in text and StatsCb(off=-1).pack() in cbs and StatsCb(off=1).pack() not in cbs
        text, kb = await reports.stats_screen(s, user, Translator("en"), -1, at(thu, 12))
        assert StatsCb(off=0).pack() in [cb for _, cb in buttons(kb)]


async def test_streak_counts_from_yesterday(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    await add_user(sessionmaker)
    for back in (1, 2):
        await add_task(sessionmaker, 1, f"t{back}", done_at=at(MON - back * DAY, 12))
    async with sessionmaker() as s:
        user = await s.get(User, 1)
        assert await stats.streak(s, user, at(MON, 10)) == 2  # type: ignore[arg-type]


# ====================================================================== export
async def _export_fixture(sm: async_sessionmaker[AsyncSession]) -> None:
    await add_user(sm, 1)
    await add_user(sm, 2)
    long_title = "Дуже довга назва завдання, яка точно не влізе в 75 байтів рядка календаря; ще трохи"
    await add_task(sm, 1, long_title, due=at(MON, 11))
    await add_task(sm, 1, "=SUM(A1:A9)", due=at(MON + DAY, 0), all_day=True)
    await add_task(sm, 1, "Done one", due=at(MON, 9), done_at=at(MON, 9))
    await add_task(sm, 2, "Other user's secret")
    rule = build_rule(RuleSpec("WEEKLY", byday=("MO",)), dt.datetime(2026, 12, 7, 9))
    async with sm() as s, s.begin():
        s.add(Reminder(user_id=1, text="Weekly planning", rrule=rule, next_run_at=at(MON + 7 * DAY, 9)))
        s.add(Note(user_id=1, text="Line one\nline two"))
        lst = UserList(owner_id=1, title="Shopping")
        s.add(lst)
        await s.flush()
        s.add(ListMember(list_id=lst.id, user_id=1, role="owner"))
        s.add(ListItem(list_id=lst.id, text="Milk", checked=True))


async def test_export_json_csv_ics(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    await _export_fixture(sessionmaker)
    async with sessionmaker() as s:
        user = await s.get(User, 1)
        data = await account.collect(s, user)  # type: ignore[arg-type]
    now = at(MON, 12)

    doc = json.loads(account.to_json(data, now))
    assert doc["profile"]["timezone"] == KYIV and len(doc["tasks"]) == 3
    assert doc["lists"][0]["items"][0] == {"text": "Milk", "checked": True, "created_at": doc["lists"][0]["items"][0]["created_at"]}
    assert "Other user's secret" not in json.dumps(doc)

    z = zipfile.ZipFile(io.BytesIO(account.to_csv_zip(data)))
    assert sorted(z.namelist()) == ["list_items.csv", "notes.csv", "reminders.csv", "tasks.csv"]
    raw = z.read("tasks.csv")
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert {r["title"] for r in rows} >= {"'=SUM(A1:A9)", "Done one"}  # formula neutralised
    notes = list(csv.DictReader(io.StringIO(z.read("notes.csv").decode("utf-8-sig"))))
    assert notes[0]["text"] == "Line one\nline two"

    ics = account.to_ics(data, now)
    assert ics.endswith(b"\r\n")
    assert all(len(line) <= 75 for line in ics.split(b"\r\n"))
    text = ics.decode().replace("\r\n ", "")  # unfold
    assert text.count("BEGIN:VEVENT") == 3  # 2 open dated tasks + 1 reminder; done task excluded
    assert "DTSTART;TZID=Europe/Kyiv:20261207T110000" in text
    assert "DTSTART;VALUE=DATE:20261208" in text
    assert "RRULE:FREQ=WEEKLY;BYDAY=MO" in text and "BEGIN:VALARM" in text
    assert "календаря\\; ще трохи" in text and "назва завдання\\," in text


# ====================================================================== delete everything
async def test_delete_everything_only_touches_own_data(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    await add_user(sessionmaker, 1)
    await add_user(sessionmaker, 2)
    await add_task(sessionmaker, 1, "mine")
    await add_task(sessionmaker, 2, "theirs")
    async with sessionmaker() as s, s.begin():
        own = UserList(owner_id=1, title="Shared by 1")
        other = UserList(owner_id=2, title="Owned by 2")
        s.add_all([own, other])
        await s.flush()
        s.add_all([
            ListMember(list_id=own.id, user_id=1, role="owner"), ListMember(list_id=own.id, user_id=2),
            ListMember(list_id=other.id, user_id=2, role="owner"), ListMember(list_id=other.id, user_id=1),
            ListItem(list_id=other.id, text="added by 1", added_by=1),
            Note(user_id=1, text="n"), Reminder(user_id=1, text="r", next_run_at=at(MON + DAY, 9)),
            FsmRecord(key="fsm:42:1:1", state="x", data={}), FsmRecord(key="fsm:42:2:2", state="y", data={}),
        ])
    async with sessionmaker() as s, s.begin():
        user = await s.get(User, 1)
        c = await account.counts(s, user)  # type: ignore[arg-type]
        assert (c.tasks, c.reminders, c.notes, c.lists, c.shared_lists) == (1, 1, 1, 1, 1)
        await account.delete_everything(s, 1, at(MON, 12))
    async with sessionmaker() as s:
        async def n(model, *where) -> int:  # type: ignore[no-untyped-def]
            return int((await s.execute(select(func.count()).select_from(model).where(*where))).scalar_one())

        assert await s.get(User, 1) is None and await s.get(User, 2) is not None
        assert await n(Task, Task.user_id == 1) == 0 and await n(Task, Task.user_id == 2) == 1
        assert await n(Note) == 0 and await n(Reminder) == 0
        assert await n(UserList) == 1 and await n(ListMember, ListMember.user_id == 1) == 0
        item = (await s.execute(select(ListItem))).scalar_one()
        assert item.text == "added by 1" and item.added_by is None
        assert [r.key for r in (await s.execute(select(FsmRecord))).scalars()] == ["fsm:42:2:2"]
        assert (await metrics.totals(s, MON))["account_deleted"] == 1


# ====================================================================== bot flows
async def test_stats_digest_settings_export_and_delete_flow(harness: BotHarness, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    await add_user(sessionmaker, 1, active=dt.datetime.now(dt.UTC))
    await add_task(sessionmaker, 1, "Привіт", due=dt.datetime.now(dt.UTC) + DAY)

    await harness.send(1, "/stats")
    assert "Статистика" in harness.fake.last_text()

    await harness.press(1, DigCb(a="open").pack())
    assert "Дайджести" in harness.fake.last_text()
    await harness.press(1, DigCb(a="setm", v="0700").pack())
    await harness.press(1, DigCb(a="setm", v="0300").pack())  # not offered: ignored
    await harness.press(1, DigCb(a="w").pack())
    await harness.press(1, DigCb(a="sete", v="off").pack())
    u = await get_user(sessionmaker)
    assert u is not None and u.morning_at == dt.time(7) and u.next_morning_at is not None
    assert u.weekly_digest is False and u.next_weekly_at is None and u.evening_at is None

    await harness.send(1, "/export")
    assert "Мої дані" in harness.fake.last_text()
    for fmt in ("json", "csv", "ics"):
        await harness.press(1, DataCb(a=fmt).pack())
    docs = [c for c in harness.fake.calls if isinstance(c, SendDocument)]
    assert [d.document.filename.rsplit(".", 1)[-1] for d in docs] == ["json", "zip", "ics"]  # type: ignore[union-attr]

    await harness.press(1, DataCb(a="del").pack())
    assert "завдань: 1" in harness.fake.last_text()
    assert await get_user(sessionmaker) is not None  # nothing deleted before confirmation
    await harness.press(1, DataCb(a="delok").pack())
    assert await get_user(sessionmaker) is None
    assert any("видалено" in t for t in harness.fake.texts(1))

    await harness.send(1, "/start")  # a fresh start works after deletion
    u = await get_user(sessionmaker)
    assert u is not None and not u.onboarded


def _harness(sm: async_sessionmaker[AsyncSession], settings: Settings) -> BotHarness:
    detach_routers()
    dp = app.build_dispatcher(sm, settings, ai_provider=None, transcriber=None)
    bot, fake = make_bot()
    return BotHarness(dp, bot, fake)


async def test_admin_panel_is_admin_only_and_anonymous(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    h = _harness(sessionmaker, settings.model_copy(update={"admin_ids": [99]}))
    now = dt.datetime.now(dt.UTC)
    await add_user(sessionmaker, 1, active=now)
    await add_user(sessionmaker, 99, active=now)
    await add_task(sessionmaker, 1, "Top secret plan")
    async with sessionmaker() as s, s.begin():
        await metrics.incr(s, metrics.AI_REQUEST, 3)
        await metrics.record_error(s, "worker", "TelegramNetworkError", "reminder:process")

    await h.send(1, "/admin")
    assert not any("Користувачів" in t for t in h.fake.texts())
    await h.press(1, AdminCb(to="system").pack())
    assert not any("Стан системи" in t for t in h.fake.texts())

    await h.send(99, "/admin")
    screens = [h.fake.last_text()]
    for to in ("usage", "system", "errors"):
        await h.press(99, AdminCb(to=to).pack())
        screens.append(h.fake.last_text())
    joined = "\n".join(screens)
    assert "Користувачів: <b>2</b>" in screens[0] and "Завдань: 1" in screens[0]
    assert "AI-запитів: <b>3</b>" in screens[1]
    assert "База даних: ✅" in screens[2] and "ще не запускався" in screens[2]
    assert "TelegramNetworkError" in screens[3] and "reminder:process" in screens[3]
    assert "Top secret plan" not in joined and ">1<" not in joined.replace("<b>1</b>", "")


async def test_worker_heartbeat_shows_in_system_status(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    bot, _ = make_bot()
    w = Worker(sessionmaker, bot, settings, sleep=no_sleep)
    now = dt.datetime.now(dt.UTC)
    await w.tick(now)
    async with sessionmaker() as s:
        hb = await s.get(Heartbeat, admin.WORKER)
        assert hb is not None and hb.data["reminders_claimed"] == 0
        status = await admin.system(s, settings, now + dt.timedelta(seconds=30))
        assert status.worker_ok and status.db_ok
        assert not (await admin.system(s, settings, now + dt.timedelta(minutes=10))).worker_ok


# ====================================================================== metrics & errors
async def test_usage_metrics_are_counted(session: AsyncSession) -> None:
    user = await create_user(session, 1)
    svc = TaskService(session, user)
    await svc.create("one")
    await svc.create("two")
    totals = await metrics.totals(session, dt.datetime.now(dt.UTC).date())
    assert totals["task_created"] == 2
    assert (await session.execute(select(func.count()).select_from(Metric))).scalar_one() == 1  # one row per day+name


async def test_error_middleware_records_class_and_place_only(sessionmaker) -> None:  # type: ignore[no-untyped-def]
    bot, fake = make_bot()

    async def boom(_event, _data):  # type: ignore[no-untyped-def]
        raise ValueError("private text: my password is hunter2")

    upd = message_update(bot, 1, "my secret note")
    await ErrorReplyMiddleware(sessionmaker)(boom, upd, {})
    async with sessionmaker() as s:
        ev = (await s.execute(select(ErrorEvent))).scalar_one()
    assert (ev.source, ev.kind, ev.place) == ("bot", "ValueError", "message:text")
    assert fake.sent()  # the user still got a friendly message
    assert event_place(message_update(bot, 1, "/stats@SmartBot extra")) == "command:stats"


# ====================================================================== demo mode
def test_demo_mode_caps_limits() -> None:
    s = Settings(bot_token="x", demo_mode=True, ai_daily_limit=30, max_tasks_per_user=2000, demo_max_records=50)
    assert (s.ai_daily_limit, s.max_tasks_per_user, s.max_lists_per_user, s.voice_max_seconds) == (10, 50, 5, 30)
    assert Settings(bot_token="x").max_tasks_per_user == 2000  # untouched when off


async def test_demo_command_seed_replace_and_purge(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    now = dt.datetime.now(dt.UTC)
    await add_user(sessionmaker, 1, active=now, created_at=now)

    off = _harness(sessionmaker, settings)
    await off.send(1, "/demo")
    assert "вимкнений" in off.fake.last_text()

    demo_settings = settings.model_copy(update={"demo_mode": True})
    h = _harness(sessionmaker, demo_settings)
    await h.send(1, "/demo")
    assert "Готово" in h.fake.last_text()

    async def counts() -> tuple[int, int, int, int]:
        async with sessionmaker() as s:
            c = await account.counts(s, await s.get(User, 1))  # type: ignore[arg-type]
            future = (await s.execute(select(func.min(Reminder.next_run_at)))).scalar_one()
            assert future > now
            return c.tasks, c.reminders, c.notes, c.lists

    first = await counts()
    assert first == (12, 3, 3, 1)
    await h.send(1, "/demo")
    assert "Продовжити" in h.fake.last_text()
    await h.press(1, DemoCb(a="run").pack())
    assert await counts() == first  # replaced, not duplicated

    async with sessionmaker() as s:
        user = await s.get(User, 1)
        st = await stats.week_stats(s, user, stats.week_start(dt.date.today()), now)  # type: ignore[arg-type]
        assert st.streak >= 1

    await h.send(5, "/start")
    assert any("демо-бот" in t for t in h.fake.texts(5))

    # cleanup: only accounts older than the TTL are erased
    async with sessionmaker() as s, s.begin():
        (await s.get(User, 1)).created_at = now - dt.timedelta(hours=25)  # type: ignore[union-attr]
    bot, _ = make_bot()
    assert await Worker(sessionmaker, bot, settings).purge_demo(now) == 0  # demo mode off: never purges
    w = Worker(sessionmaker, bot, demo_settings)
    assert await w.purge_demo(now) == 1
    assert await w.purge_demo(now + dt.timedelta(minutes=1)) == 0  # throttled
    assert await get_user(sessionmaker, 1) is None and await get_user(sessionmaker, 5) is not None


@pytest.mark.parametrize("lang", ["uk", "en", "ru"])
async def test_demo_seed_every_language(session: AsyncSession, lang: str) -> None:
    user = await create_user(session, 7, lang=lang)
    await demo.seed(session, user)
    titles = [t.title for t in (await session.execute(select(Task))).scalars()]
    assert len(titles) == 12 and len(set(titles)) == 12
