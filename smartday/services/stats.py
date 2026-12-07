"""Personal productivity statistics (one user's own data only).

``week_stats`` is shared by the /stats screen and the weekly digest, so both
always show the same numbers. Weeks run Monday-Sunday in the user's time zone.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from smartday.db.models import Note, Task, User
from smartday.parsing.recurrence import local_now, to_local, to_utc
from smartday.repositories import NoteRepository, TaskRepository

STREAK_LOOKBACK_DAYS = 90


@dataclass
class WeekStats:
    start: dt.date  # local Monday
    created: int = 0
    completed: int = 0
    planned: int = 0  # tasks due this week
    planned_done: int = 0
    per_day: list[int] = field(default_factory=lambda: [0] * 7)  # completed per weekday
    top_categories: list[tuple[str, int]] = field(default_factory=list)
    notes: int = 0
    prev_completed: int = 0
    overdue_now: int = 0
    streak: int = 0

    @property
    def end(self) -> dt.date:
        return self.start + dt.timedelta(days=6)

    @property
    def is_empty(self) -> bool:
        return not (self.created or self.completed or self.planned or self.notes)


def week_start(day: dt.date, offset: int = 0) -> dt.date:
    """Monday of the week containing ``day``, shifted by ``offset`` weeks."""
    return day - dt.timedelta(days=day.weekday()) + dt.timedelta(weeks=offset)


def _bounds(user: User, start: dt.date, days: int) -> tuple[dt.datetime, dt.datetime]:
    a = to_utc(dt.datetime.combine(start, dt.time()), user.timezone)
    b = to_utc(dt.datetime.combine(start + dt.timedelta(days=days), dt.time()), user.timezone)
    return a, b


async def streak(session: AsyncSession, user: User, now: dt.datetime) -> int:
    """Days in a row (ending today, or yesterday if nothing is done yet today) with a completed task."""
    today = local_now(user.timezone, now).date()
    since, _ = _bounds(user, today - dt.timedelta(days=STREAK_LOOKBACK_DAYS), 1)
    done = await TaskRepository(session, user.id).list(Task.done.is_(True), Task.done_at >= since)
    days = {to_local(t.done_at, user.timezone).date() for t in done if t.done_at is not None}
    day = today if today in days else today - dt.timedelta(days=1)
    n = 0
    while day in days:
        n += 1
        day -= dt.timedelta(days=1)
    return n


async def week_stats(session: AsyncSession, user: User, start: dt.date, now: dt.datetime | None = None) -> WeekStats:
    now = now or dt.datetime.now(dt.UTC)
    a, b = _bounds(user, start, 7)
    pa, _ = _bounds(user, start - dt.timedelta(days=7), 7)
    repo = TaskRepository(session, user.id)
    st = WeekStats(start=start)

    st.created = await repo.count(Task.created_at >= a, Task.created_at < b)
    done = await repo.list(Task.done.is_(True), Task.done_at >= a, Task.done_at < b)
    st.completed = len(done)
    cats: Counter[str] = Counter()
    for t in done:
        assert t.done_at is not None
        st.per_day[to_local(t.done_at, user.timezone).weekday()] += 1
        cats[t.category] += 1
    st.top_categories = cats.most_common(3)

    planned = await repo.list(Task.due_at >= a, Task.due_at < b)
    st.planned = len(planned)
    st.planned_done = sum(1 for t in planned if t.done)
    st.prev_completed = await repo.count(Task.done.is_(True), Task.done_at >= pa, Task.done_at < a)
    st.notes = await NoteRepository(session, user.id).count(Note.created_at >= a, Note.created_at < b)
    today_start, _ = _bounds(user, local_now(user.timezone, now).date(), 1)
    st.overdue_now = await repo.count(Task.done.is_(False), Task.due_at < today_start)
    st.streak = await streak(session, user, now)
    return st
