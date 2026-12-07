"""Morning plan, evening summary and weekly digest: schedule and content.

Scheduling: every user row stores the next UTC moment of each digest
(``next_morning_at`` ...). The worker claims due rows, moves the moment to the
next occurrence *before* sending (at most once: a crash never causes a repeat)
and then sends. Digest times are local wall-clock times, so a time-zone change
calls ``reschedule``.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from smartday.db.models import Reminder, Task, User
from smartday.parsing.recurrence import local_now, to_utc
from smartday.repositories import ReminderRepository, TaskRepository
from smartday.services import stats

KINDS = ("morning", "evening", "weekly")
NEXT_FIELD = {"morning": "next_morning_at", "evening": "next_evening_at", "weekly": "next_weekly_at"}
WEEKLY_WEEKDAY = 6  # Sunday
WEEKLY_FALLBACK = dt.time(19, 0)  # weekly digest time when the evening summary is off
LATE_LIMIT = dt.timedelta(hours=3)  # a digest this late (worker was down) is skipped
INACTIVE_AFTER = dt.timedelta(days=14)  # no digests for users who stopped using the bot
MAX_LINES = 8


def local_time(user: User, kind: str) -> dt.time | None:
    if kind == "morning":
        return user.morning_at
    if kind == "evening":
        return user.evening_at
    return (user.evening_at or WEEKLY_FALLBACK) if user.weekly_digest else None


def next_fire(user: User, kind: str, now: dt.datetime) -> dt.datetime | None:
    """Next UTC moment strictly after ``now`` for this digest, or None if it is off."""
    t = local_time(user, kind)
    if t is None:
        return None
    today = local_now(user.timezone, now).date()
    step = dt.timedelta(days=7 if kind == "weekly" else 1)
    day = today + dt.timedelta(days=(WEEKLY_WEEKDAY - today.weekday()) % 7) if kind == "weekly" else today
    fire = to_utc(dt.datetime.combine(day, t), user.timezone)
    while fire <= now:
        day += step
        fire = to_utc(dt.datetime.combine(day, t), user.timezone)
    return fire


def reschedule(user: User, now: dt.datetime | None = None) -> None:
    now = now or dt.datetime.now(dt.UTC)
    for kind in KINDS:
        setattr(user, NEXT_FIELD[kind], next_fire(user, kind, now))


def is_dormant(user: User, now: dt.datetime) -> bool:
    return user.is_blocked or not user.onboarded or now - user.last_active_at > INACTIVE_AFTER


# ------------------------------------------------------------------ content
@dataclass
class MorningPlan:
    date: dt.date
    tasks: list[Task] = field(default_factory=list)  # due today, unfinished
    overdue: list[Task] = field(default_factory=list)
    reminders: list[Reminder] = field(default_factory=list)  # still ahead today

    @property
    def is_empty(self) -> bool:
        return not (self.tasks or self.overdue or self.reminders)


@dataclass
class EveningSummary:
    date: dt.date
    done: int = 0  # finished today
    left: list[Task] = field(default_factory=list)  # due today, still open
    tomorrow: int = 0

    @property
    def is_empty(self) -> bool:
        return not (self.done or self.left or self.tomorrow)


def _day(user: User, day: dt.date) -> tuple[dt.datetime, dt.datetime]:
    a = to_utc(dt.datetime.combine(day, dt.time()), user.timezone)
    return a, to_utc(dt.datetime.combine(day + dt.timedelta(days=1), dt.time()), user.timezone)


async def morning(session: AsyncSession, user: User, now: dt.datetime) -> MorningPlan:
    today = local_now(user.timezone, now).date()
    a, b = _day(user, today)
    tasks = TaskRepository(session, user.id)
    open_ = Task.done.is_(False)
    plan = MorningPlan(date=today)
    plan.tasks = await tasks.list(open_, Task.due_at >= a, Task.due_at < b, order_by=[Task.due_at, Task.id])
    plan.overdue = await tasks.list(open_, Task.due_at < a, order_by=[Task.due_at])
    plan.reminders = await ReminderRepository(session, user.id).list(
        Reminder.status == "active", Reminder.next_run_at >= now, Reminder.next_run_at < b,
        Reminder.task_id.is_(None), order_by=[Reminder.next_run_at],
    )
    return plan


async def evening(session: AsyncSession, user: User, now: dt.datetime) -> EveningSummary:
    today = local_now(user.timezone, now).date()
    a, b = _day(user, today)
    _, c = _day(user, today + dt.timedelta(days=1))
    tasks = TaskRepository(session, user.id)
    s = EveningSummary(date=today)
    s.done = await tasks.count(Task.done.is_(True), Task.done_at >= a, Task.done_at < b)
    s.left = await tasks.list(Task.done.is_(False), Task.due_at >= a, Task.due_at < b, order_by=[Task.due_at])
    s.tomorrow = await tasks.count(Task.done.is_(False), Task.due_at >= b, Task.due_at < c)
    return s


async def weekly(session: AsyncSession, user: User, now: dt.datetime) -> stats.WeekStats:
    start = stats.week_start(local_now(user.timezone, now).date())
    return await stats.week_stats(session, user, start, now)
