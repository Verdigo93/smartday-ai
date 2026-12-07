"""End-to-end chat flows that the coverage report showed as untested: the inline date picker and notes."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.bot.callbacks import CalCb, NoteCb, TaskCb
from smartday.db.models import Note, Reminder, Task
from smartday.services.tasks import TaskService
from tests.conftest import create_user

KYIV = ZoneInfo("Europe/Kyiv")


async def new_task(sm: async_sessionmaker[AsyncSession], uid: int = 1) -> int:
    async with sm() as s:
        user = await create_user(s, uid, lang="en")
        task = await TaskService(s, user).create("Call Ann")
        await s.commit()
        return task.id


async def get_task(sm: async_sessionmaker[AsyncSession], tid: int) -> Task:
    async with sm() as s:
        task = await s.get(Task, tid)
        assert task is not None
        return task


def tomorrow() -> dt.date:
    return dt.datetime.now(KYIV).date() + dt.timedelta(days=1)


def cal(a: str, d: dt.date, v: str = "") -> str:
    return CalCb(a=a, y=d.year, m=d.month, d=d.day, v=v).pack()


async def test_pick_date_and_time_sets_a_reminder(harness, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    tid = await new_task(sessionmaker)
    d = tomorrow()
    await harness.press(1, TaskCb(a="date", id=tid).pack())
    assert "Pick a date" in harness.fake.last_text()
    nxt = (d.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    await harness.press(1, CalCb(a="nav", y=nxt.year, m=nxt.month).pack())  # browse to next month and back
    await harness.press(1, CalCb(a="nav", y=d.year, m=d.month).pack())
    await harness.press(1, cal("day", d))
    assert "pick a reminder time" in harness.fake.last_text()
    await harness.press(1, cal("time", d, "0930"))

    task = await get_task(sessionmaker, tid)
    assert task.due_at is not None and task.due_at.astimezone(KYIV).replace(tzinfo=None) == dt.datetime.combine(d, dt.time(9, 30))
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Reminder).where(Reminder.task_id == tid)) == 1


async def test_typed_time_validation_and_past_times(harness, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    tid = await new_task(sessionmaker)
    today = dt.datetime.now(KYIV).date()
    await harness.press(1, TaskCb(a="date", id=tid).pack())
    await harness.press(1, cal("type", today))
    assert "Type a time" in harness.fake.last_text()
    await harness.send(1, "half past something")
    assert "can't read that time" in harness.fake.last_text()
    await harness.send(1, "00:00")  # already passed today
    assert "already passed" in harness.fake.last_text()
    await harness.press(1, TaskCb(a="date", id=tid).pack())
    await harness.press(1, cal("type", tomorrow()))
    await harness.send(1, "14:30")
    task = await get_task(sessionmaker, tid)
    assert task.due_at is not None and task.due_at.astimezone(KYIV).time() == dt.time(14, 30)


async def test_all_day_and_no_date(harness, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    tid = await new_task(sessionmaker)
    d = tomorrow()
    await harness.press(1, TaskCb(a="date", id=tid).pack())
    await harness.press(1, cal("notime", d))
    task = await get_task(sessionmaker, tid)
    assert task.all_day and task.due_at is not None
    await harness.press(1, TaskCb(a="date", id=tid).pack())
    await harness.press(1, CalCb(a="nodate").pack())
    assert (await get_task(sessionmaker, tid)).due_at is None


async def test_cancel_and_stale_calendar_buttons(harness, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    tid = await new_task(sessionmaker)
    d = tomorrow()
    await harness.press(1, TaskCb(a="date", id=tid).pack())
    await harness.press(1, CalCb(a="cancel").pack())
    assert "Cancelled" in harness.fake.last_text()
    harness.fake.clear()
    for data in (CalCb(a="nav", y=d.year, m=d.month).pack(), cal("day", d), cal("time", d, "1000"), cal("type", d),
                 cal("notime", d), CalCb(a="nodate").pack()):
        await harness.press(1, data)  # buttons of a closed calendar do nothing harmful
    assert harness.fake.alerts().count("Cancelled.") == 6
    assert (await get_task(sessionmaker, tid)).due_at is None


async def test_note_create_open_delete(harness, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    async with sessionmaker() as s:
        await create_user(s, 1, lang="en")
        await s.commit()
    await harness.press(1, NoteCb(a="new").pack())
    assert "Type the note" in harness.fake.last_text()
    await harness.send(1, "Gift ideas: book <b>")
    assert "Note saved" in harness.fake.last_text()
    async with sessionmaker() as s:
        note = (await s.execute(select(Note))).scalar_one()
    await harness.press(1, NoteCb(a="open", id=note.id).pack())
    assert "Gift ideas: book &lt;b&gt;" in harness.fake.last_text()  # user text is HTML-escaped
    await harness.press(1, NoteCb(a="del", id=note.id).pack())
    await harness.press(1, NoteCb(a="delok", id=note.id).pack())
    assert "Deleted" in harness.fake.last_text()
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Note)) == 0


async def test_cannot_open_someone_elses_task_calendar(harness, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    tid = await new_task(sessionmaker, uid=1)
    async with sessionmaker() as s:
        await create_user(s, 2, lang="en")
        await s.commit()
    harness.fake.clear()
    await harness.press(2, TaskCb(a="date", id=tid).pack())
    assert not any("Pick a date" in t for t in harness.fake.texts())
