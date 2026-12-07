"""Tasks: CRUD, completion, due dates, day planning."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.config import get_settings
from smartday.db.models import Reminder, Task, User
from smartday.parsing.recurrence import to_utc
from smartday.repositories import ReminderRepository, TaskRepository
from smartday.services import metrics, undo
from smartday.services.errors import InvalidInput, LimitExceeded, NotFound
from smartday.services.reminders import ReminderService, clean_text

CATEGORIES = ("work", "personal", "home", "health", "study", "shopping", "other")
PRIORITIES = (1, 2, 3)


class TaskService:
    def __init__(self, session: AsyncSession, user: User) -> None:
        self.session = session
        self.user = user
        self.repo = TaskRepository(session, user.id)

    async def create(
        self,
        title: str,
        *,
        category: str = "other",
        priority: int = 2,
        due_local: dt.datetime | None = None,
        remind: bool = False,
        all_day: bool = False,
        now: dt.datetime | None = None,
    ) -> Task:
        now = now or dt.datetime.now(dt.UTC)
        title = clean_text(title)
        if category not in CATEGORIES or priority not in PRIORITIES:
            raise InvalidInput()
        if await self.repo.count() >= get_settings().max_tasks_per_user:
            raise LimitExceeded()
        task = await self.repo.add(
            Task(
                user_id=self.user.id,
                title=title,
                category=category,
                priority=priority,
                due_at=to_utc(due_local, self.user.timezone) if due_local else None,
                all_day=bool(all_day and due_local),
            )
        )
        if remind and due_local is not None and not all_day:
            await ReminderService(self.session, self.user).create(
                title, due_local, task_id=task.id, now=now, record_undo=False
            )
        await undo.record(self.session, self.user.id, "task_created", [undo.op_delete(task)])
        await metrics.incr(self.session, metrics.TASK_CREATED, now=now)
        return task

    async def get(self, task_id: int) -> Task:
        task = await self.repo.get(task_id)
        if task is None:
            raise NotFound()
        return task

    async def active(self, limit: int | None = None, offset: int = 0) -> list[Task]:
        return await self.repo.list(
            Task.done.is_(False),
            order_by=[Task.priority.desc(), Task.due_at.is_(None), Task.due_at, Task.id],
            limit=limit,
            offset=offset,
        )

    async def count_active(self) -> int:
        return await self.repo.count(Task.done.is_(False))

    async def completed(self, limit: int = 10, offset: int = 0) -> list[Task]:
        return await self.repo.list(Task.done.is_(True), order_by=[Task.done_at.desc()], limit=limit, offset=offset)

    async def count_completed(self) -> int:
        return await self.repo.count(Task.done.is_(True))

    async def for_day(self, day_start_utc: dt.datetime, day_end_utc: dt.datetime) -> list[Task]:
        """Tasks due within the day plus overdue unfinished ones, and tasks done that day."""
        return await self.repo.list(
            or_(
                (Task.done.is_(False)) & (Task.due_at < day_end_utc),
                (Task.due_at >= day_start_utc) & (Task.due_at < day_end_utc),
                (Task.done.is_(True)) & (Task.done_at >= day_start_utc) & (Task.done_at < day_end_utc),
            ),
            order_by=[Task.done, Task.due_at, Task.id],
        )

    async def set_done(self, task_id: int, done: bool = True, now: dt.datetime | None = None) -> Task:
        now = now or dt.datetime.now(dt.UTC)
        task = await self.get(task_id)
        ops = [undo.op_update(task, "done", "done_at")]
        task.done, task.done_at = done, (now if done else None)
        if done:
            # stop pending one-off reminders of a finished task
            for rem in await ReminderRepository(self.session, self.user.id).list(
                Reminder.task_id == task.id, Reminder.rrule.is_(None), Reminder.status.in_(("active", "fired"))
            ):
                ops.append(undo.op_update(rem, "status"))
                rem.status = "done"
        await undo.record(self.session, self.user.id, "task_done" if done else "task_reopened", ops)
        await self.session.flush()
        return task

    async def update(
        self,
        task_id: int,
        *,
        title: str | None = None,
        category: str | None = None,
        priority: int | None = None,
    ) -> Task:
        task = await self.get(task_id)
        fields: list[str] = []
        if title is not None:
            title = clean_text(title)
            fields.append("title")
        if category is not None:
            if category not in CATEGORIES:
                raise InvalidInput()
            fields.append("category")
        if priority is not None:
            if priority not in PRIORITIES:
                raise InvalidInput()
            fields.append("priority")
        await undo.record(self.session, self.user.id, "task_edited", [undo.op_update(task, *fields)])
        if title is not None:
            task.title = title
            for rem in await ReminderRepository(self.session, self.user.id).list(Reminder.task_id == task.id):
                rem.text = title
        if category is not None:
            task.category = category
        if priority is not None:
            task.priority = priority
        await self.session.flush()
        return task

    async def set_due(
        self,
        task_id: int,
        due_local: dt.datetime | None,
        remind: bool,
        *,
        all_day: bool = False,
        now: dt.datetime | None = None,
    ) -> Task:
        now = now or dt.datetime.now(dt.UTC)
        task = await self.get(task_id)
        ops = [undo.op_update(task, "due_at", "all_day")]
        task.due_at = to_utc(due_local, self.user.timezone) if due_local else None
        task.all_day = bool(all_day and due_local)
        ops += await ReminderService(self.session, self.user).reschedule_for_task(
            task, due_local if remind and not all_day else None, now
        )
        await undo.record(self.session, self.user.id, "task_due", ops)
        await self.session.flush()
        return task

    async def delete(self, task_id: int) -> None:
        task = await self.get(task_id)
        rems = await ReminderRepository(self.session, self.user.id).list(Reminder.task_id == task.id)
        ops = [undo.op_insert(task)] + [undo.op_insert(r) for r in rems]
        await undo.record(self.session, self.user.id, "task_deleted", ops)
        for r in rems:
            await self.session.delete(r)
        await self.repo.remove(task)
