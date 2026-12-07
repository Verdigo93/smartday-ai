"""Services: data isolation, sharing permissions, undo, validation, quiet hours."""

from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.db.models import Reminder, User
from smartday.services import undo
from smartday.services import users as user_service
from smartday.services.errors import Forbidden, InvalidInput, NotFound
from smartday.services.lists import ListService, split_items
from smartday.services.notes import NoteService
from smartday.services.reminders import ReminderService
from smartday.services.tasks import TaskService
from tests.conftest import create_user

NOW = dt.datetime(2026, 12, 7, 9, 0, tzinfo=dt.UTC)
TOMORROW_10 = dt.datetime(2026, 12, 8, 10, 0)


# ------------------------------------------------------------------ isolation
async def test_user_cannot_touch_other_users_tasks(session: AsyncSession) -> None:
    alice, bob = await create_user(session, 1), await create_user(session, 2)
    task = await TaskService(session, alice).create("Alice secret", now=NOW)
    bob_tasks = TaskService(session, bob)
    with pytest.raises(NotFound):
        await bob_tasks.get(task.id)
    with pytest.raises(NotFound):
        await bob_tasks.delete(task.id)
    with pytest.raises(NotFound):
        await bob_tasks.set_done(task.id)
    with pytest.raises(NotFound):
        await bob_tasks.update(task.id, title="hacked")
    assert await bob_tasks.active() == []
    assert (await TaskService(session, alice).get(task.id)).title == "Alice secret"


async def test_user_cannot_touch_other_users_notes_and_reminders(session: AsyncSession) -> None:
    alice, bob = await create_user(session, 1), await create_user(session, 2)
    note = await NoteService(session, alice).create("private")
    rem = await ReminderService(session, alice).create("private", TOMORROW_10, now=NOW)
    with pytest.raises(NotFound):
        await NoteService(session, bob).get(note.id)
    with pytest.raises(NotFound):
        await NoteService(session, bob).delete(note.id)
    for action in ("get", "delete", "mark_done"):
        with pytest.raises(NotFound):
            await getattr(ReminderService(session, bob), action)(rem.id)
    with pytest.raises(NotFound):
        await ReminderService(session, bob).snooze(rem.id, dt.timedelta(minutes=15))
    with pytest.raises(NotFound):  # cannot attach a reminder to someone else's task
        task = await TaskService(session, alice).create("t", now=NOW)
        await ReminderService(session, bob).create("x", TOMORROW_10, task_id=task.id, now=NOW)


async def test_undo_never_crosses_users(session: AsyncSession) -> None:
    alice, bob = await create_user(session, 1), await create_user(session, 2)
    await TaskService(session, alice).create("Alice task", now=NOW)
    assert await undo.undo_last(session, bob.id, now=NOW) is None
    assert await TaskService(session, alice).count_active() == 1


async def test_tampered_undo_entry_is_ignored(session: AsyncSession) -> None:
    alice, bob = await create_user(session, 1), await create_user(session, 2)
    task = await TaskService(session, alice).create("Alice task", now=NOW)
    # Bob somehow gets an undo entry that would delete Alice's task
    await undo.record(session, bob.id, "task_created", [{"op": "delete", "model": "task", "id": task.id}])
    await undo.undo_last(session, bob.id, now=NOW)
    assert await TaskService(session, alice).count_active() == 1


# ------------------------------------------------------------------ shared lists
async def test_list_sharing_and_permissions(session: AsyncSession) -> None:
    alice, bob, eve = await create_user(session, 1), await create_user(session, 2), await create_user(session, 3)
    a = ListService(session, alice)
    lst = await a.create("Family")
    items = await a.add_items(lst.id, "milk, eggs and bread")
    assert [i.text for i in items] == ["Milk", "Eggs", "Bread"]

    # strangers see nothing
    with pytest.raises(NotFound):
        await ListService(session, eve).items(lst.id)
    with pytest.raises(NotFound):
        await ListService(session, eve).toggle(items[0].id)
    with pytest.raises(NotFound):
        await ListService(session, eve).add_items(lst.id, "spam")

    token = await a.invite_token(lst.id)
    joined, new = await ListService(session, bob).join(token)
    assert joined.id == lst.id and new
    b = ListService(session, bob)
    await b.add_items(lst.id, "butter")
    await b.toggle(items[0].id)
    assert len(await a.items(lst.id)) == 4

    # members cannot delete, invite or remove people
    with pytest.raises(Forbidden):
        await b.delete(lst.id)
    with pytest.raises(Forbidden):
        await b.invite_token(lst.id)
    with pytest.raises(Forbidden):
        await b.remove_member(lst.id, alice.id)
    # owner cannot "leave"
    with pytest.raises(Forbidden):
        await a.leave(lst.id)

    # regenerating the link revokes the old one
    await a.invite_token(lst.id, regenerate=True)
    with pytest.raises(NotFound):
        await ListService(session, eve).join(token)

    await b.leave(lst.id)
    with pytest.raises(NotFound):
        await b.items(lst.id)


async def test_invalid_invite_tokens(session: AsyncSession) -> None:
    eve = await create_user(session, 3)
    for token in ("", "short", "../../etc", "x" * 100, "' OR 1=1 --"):
        with pytest.raises(NotFound):
            await ListService(session, eve).join(token)


async def test_delete_list_removes_items(session: AsyncSession) -> None:
    alice = await create_user(session, 1)
    a = ListService(session, alice)
    lst = await a.create("Tmp")
    await a.add_items(lst.id, "a, b")
    await a.delete(lst.id)
    assert await a.all() == []


def test_split_items() -> None:
    assert split_items("молоко, яйця і хліб") == ["Молоко", "Яйця", "Хліб"]
    assert split_items("apples\nbananas; pears") == ["Apples", "Bananas", "Pears"]
    assert split_items("  ,, ") == []


# ------------------------------------------------------------------ undo
async def test_undo_task_create_delete_and_done(session: AsyncSession) -> None:
    alice = await create_user(session, 1)
    svc = TaskService(session, alice)
    task = await svc.create("Write report", due_local=TOMORROW_10, remind=True, now=NOW)
    assert await ReminderService(session, alice).count_active() == 1

    await svc.set_done(task.id, now=NOW)
    assert (await svc.get(task.id)).done
    assert await undo.undo_last(session, alice.id, now=NOW) == "task_done"
    assert not (await svc.get(task.id)).done

    await svc.delete(task.id)
    assert await svc.count_active() == 0
    assert await ReminderService(session, alice).count_active() == 0
    assert await undo.undo_last(session, alice.id, now=NOW) == "task_deleted"
    restored = await svc.get(task.id)
    assert restored.title == "Write report"
    assert await ReminderService(session, alice).count_active() == 1  # reminder restored too

    assert await undo.undo_last(session, alice.id, now=NOW) == "task_created"
    assert await svc.count_active() == 0
    assert await undo.undo_last(session, alice.id, now=NOW) is None


async def test_undo_expires(session: AsyncSession) -> None:
    alice = await create_user(session, 1)
    await NoteService(session, alice).create("n")
    later = dt.datetime.now(dt.UTC) + dt.timedelta(hours=2)
    assert await undo.undo_last(session, alice.id, now=later) is None


async def test_undo_list_changes(session: AsyncSession) -> None:
    alice = await create_user(session, 1)
    a = ListService(session, alice)
    lst = await a.create("Shop")
    items = await a.add_items(lst.id, "a, b, c")
    await a.toggle(items[0].id)
    await a.clear_checked(lst.id)
    assert len(await a.items(lst.id)) == 2
    assert await undo.undo_last(session, alice.id, now=NOW) == "items_cleared"
    assert len(await a.items(lst.id)) == 3


# ------------------------------------------------------------------ validation
async def test_validation(session: AsyncSession) -> None:
    alice = await create_user(session, 1)
    svc = TaskService(session, alice)
    with pytest.raises(InvalidInput):
        await svc.create("   ", now=NOW)
    with pytest.raises(InvalidInput):
        await svc.create("x" * 501, now=NOW)
    with pytest.raises(InvalidInput):
        await svc.create("ok", category="hack", now=NOW)
    with pytest.raises(InvalidInput):
        await svc.create("ok", priority=9, now=NOW)
    with pytest.raises(InvalidInput):  # reminders in the past are rejected
        await ReminderService(session, alice).create("late", dt.datetime(2020, 1, 1, 10), now=NOW)


async def test_task_limit(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    from smartday.config import get_settings
    from smartday.services.errors import LimitExceeded

    monkeypatch.setattr(get_settings(), "max_tasks_per_user", 2)
    alice = await create_user(session, 1)
    svc = TaskService(session, alice)
    await svc.create("1", now=NOW)
    await svc.create("2", now=NOW)
    with pytest.raises(LimitExceeded):
        await svc.create("3", now=NOW)


# ------------------------------------------------------------------ reminders
async def test_snooze_recurring_keeps_series(session: AsyncSession) -> None:
    from smartday.parsing.recurrence import RuleSpec, build_rule

    alice = await create_user(session, 1)
    svc = ReminderService(session, alice)
    rule = build_rule(RuleSpec("DAILY"), TOMORROW_10)
    rem = await svc.create("Pills", TOMORROW_10, rule, now=NOW)
    copy = await svc.snooze(rem.id, dt.timedelta(minutes=15), now=NOW)
    assert copy.id != rem.id and copy.rrule is None
    assert (await svc.get(rem.id)).rrule == rule


async def test_done_on_one_off_closes_task(session: AsyncSession) -> None:
    alice = await create_user(session, 1)
    task = await TaskService(session, alice).create("Call", due_local=TOMORROW_10, remind=True, now=NOW)
    rem = (await ReminderService(session, alice).active())[0]
    await ReminderService(session, alice).mark_done(rem.id, now=NOW)
    assert (await TaskService(session, alice).get(task.id)).done
    assert (await session.get(Reminder, rem.id)).status == "done"  # type: ignore[union-attr]


# ------------------------------------------------------------------ users
def test_timezone_parsing() -> None:
    assert user_service.parse_timezone("Europe/Kyiv") == "Europe/Kyiv"
    assert user_service.parse_timezone("europe/london") == "Europe/London"
    assert user_service.parse_timezone("+3") == "Etc/GMT-3"
    assert user_service.parse_timezone("UTC-5") == "Etc/GMT+5"
    assert user_service.parse_timezone("utc") == "UTC"
    for bad in ("Mars/Olympus", "+99", "abc", ""):
        with pytest.raises(InvalidInput):
            user_service.parse_timezone(bad)


def test_quiet_hours_across_midnight() -> None:
    u = User(id=1, quiet_start=dt.time(22), quiet_end=dt.time(7))
    assert user_service.in_quiet_hours(u, dt.datetime(2026, 1, 1, 23, 30))
    assert user_service.in_quiet_hours(u, dt.datetime(2026, 1, 1, 6, 59))
    assert not user_service.in_quiet_hours(u, dt.datetime(2026, 1, 1, 7, 0))
    assert not user_service.in_quiet_hours(u, dt.datetime(2026, 1, 1, 12, 0))
    assert user_service.quiet_end_after(u, dt.datetime(2026, 1, 1, 23, 30)) == dt.datetime(2026, 1, 2, 7, 0)
    assert user_service.quiet_end_after(u, dt.datetime(2026, 1, 2, 3, 0)) == dt.datetime(2026, 1, 2, 7, 0)


def test_quiet_hours_same_day() -> None:
    u = User(id=1, quiet_start=dt.time(13), quiet_end=dt.time(14))
    assert user_service.in_quiet_hours(u, dt.datetime(2026, 1, 1, 13, 30))
    assert not user_service.in_quiet_hours(u, dt.datetime(2026, 1, 1, 14, 30))
    with pytest.raises(InvalidInput):
        user_service.set_quiet_hours(u, dt.time(10), dt.time(10))
