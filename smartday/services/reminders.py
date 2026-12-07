"""Reminders: creation, snoozing, completion."""

from __future__ import annotations

import datetime as dt

from sqlalchemy.ext.asyncio import AsyncSession

from smartday.config import get_settings
from smartday.db.models import Reminder, Task, User
from smartday.parsing.recurrence import next_run_utc, to_local, to_utc
from smartday.repositories import ReminderRepository, TaskRepository
from smartday.services import metrics, undo
from smartday.services.errors import InvalidInput, LimitExceeded, NotFound

MAX_TEXT = 500


def clean_text(text: str, limit: int = MAX_TEXT) -> str:
    text = " ".join(text.split())
    if not text:
        raise InvalidInput("err.empty")
    if len(text) > limit:
        raise InvalidInput("err.too_long", limit=limit)
    return text


class ReminderService:
    def __init__(self, session: AsyncSession, user: User) -> None:
        self.session = session
        self.user = user
        self.repo = ReminderRepository(session, user.id)

    async def create(
        self,
        text: str,
        when_local: dt.datetime,
        rrule: str | None = None,
        task_id: int | None = None,
        *,
        now: dt.datetime | None = None,
        record_undo: bool = True,
    ) -> Reminder:
        now = now or dt.datetime.now(dt.UTC)
        text = clean_text(text)
        if await self.repo.count(Reminder.status == "active") >= get_settings().max_reminders_per_user:
            raise LimitExceeded()
        run_at = to_utc(when_local, self.user.timezone)
        if run_at <= now:
            raise InvalidInput("err.in_past")
        if task_id is not None and await TaskRepository(self.session, self.user.id).get(task_id) is None:
            raise NotFound()
        rem = await self.repo.add(
            Reminder(user_id=self.user.id, text=text, rrule=rrule, next_run_at=run_at, task_id=task_id)
        )
        if record_undo:
            await undo.record(self.session, self.user.id, "reminder_created", [undo.op_delete(rem)])
        await metrics.incr(self.session, metrics.REMINDER_CREATED, now=now)
        return rem

    async def get(self, reminder_id: int) -> Reminder:
        rem = await self.repo.get(reminder_id)
        if rem is None:
            raise NotFound()
        return rem

    async def active(self, limit: int | None = None, offset: int = 0) -> list[Reminder]:
        return await self.repo.list(
            Reminder.status == "active", order_by=[Reminder.next_run_at], limit=limit, offset=offset
        )

    async def count_active(self) -> int:
        return await self.repo.count(Reminder.status == "active")

    async def delete(self, reminder_id: int) -> None:
        rem = await self.get(reminder_id)
        await undo.record(self.session, self.user.id, "reminder_deleted", [undo.op_insert(rem)])
        await self.repo.remove(rem)

    async def mark_done(self, reminder_id: int, now: dt.datetime | None = None) -> Reminder:
        """'Done' button. One-off: closes the reminder (and its task).
        Recurring: this occurrence is done, the series continues."""
        now = now or dt.datetime.now(dt.UTC)
        rem = await self.get(reminder_id)
        ops = [undo.op_update(rem, "status")]
        if rem.rrule is None:
            rem.status = "done"
        if rem.task_id is not None and rem.rrule is None:
            task = await TaskRepository(self.session, self.user.id).get(rem.task_id)
            if task is not None and not task.done:
                ops.append(undo.op_update(task, "done", "done_at"))
                task.done, task.done_at = True, now
        await undo.record(self.session, self.user.id, "reminder_done", ops)
        await self.session.flush()
        return rem

    async def snooze(self, reminder_id: int, delta: dt.timedelta, now: dt.datetime | None = None) -> Reminder:
        now = now or dt.datetime.now(dt.UTC)
        rem = await self.get(reminder_id)
        return await self._reschedule(rem, now + delta)

    async def snooze_tomorrow(self, reminder_id: int, now: dt.datetime | None = None) -> Reminder:
        now = now or dt.datetime.now(dt.UTC)
        rem = await self.get(reminder_id)
        fired = rem.last_sent_at or now
        local = to_local(fired, self.user.timezone)
        local_now = to_local(now, self.user.timezone)
        target = dt.datetime.combine(local_now.date() + dt.timedelta(days=1), local.time().replace(second=0, microsecond=0))
        return await self._reschedule(rem, to_utc(target, self.user.timezone))

    async def _reschedule(self, rem: Reminder, run_at: dt.datetime) -> Reminder:
        if rem.rrule is not None:
            # keep the series intact; add a one-off copy for the snoozed occurrence
            copy = await self.repo.add(
                Reminder(user_id=self.user.id, text=rem.text, task_id=rem.task_id, next_run_at=run_at)
            )
            await undo.record(self.session, self.user.id, "reminder_snoozed", [undo.op_delete(copy)])
            return copy
        await undo.record(
            self.session, self.user.id, "reminder_snoozed", [undo.op_update(rem, "status", "next_run_at", "send_attempts")]
        )
        rem.status, rem.next_run_at, rem.send_attempts, rem.locked_until = "active", run_at, 0, None
        await self.session.flush()
        return rem

    async def reschedule_for_task(self, task: Task, when_local: dt.datetime | None, now: dt.datetime) -> list[dict]:
        """Replace one-off reminders of a task. Returns undo ops."""
        ops: list[dict] = []
        for rem in await self.repo.list(Reminder.task_id == task.id, Reminder.rrule.is_(None)):
            ops.append(undo.op_insert(rem))
            await self.repo.remove(rem)
        if when_local is not None and to_utc(when_local, self.user.timezone) > now:
            rem = await self.create(task.title, when_local, task_id=task.id, now=now, record_undo=False)
            ops.insert(0, undo.op_delete(rem))
        return ops


def compute_next(rem: Reminder, tz: str, now: dt.datetime) -> dt.datetime | None:
    """Next fire time for a recurring reminder (skips occurrences missed while down)."""
    if rem.rrule is None:
        return None
    after = max(rem.next_run_at, now)
    return next_run_utc(rem.rrule, tz, after)
