"""Aggregated, anonymous figures for the admin panel.

By design nothing here returns a user id, a title, a note or any other text a
user typed: only counts, timings and error class names.
"""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.config import Settings
from smartday.db.models import ErrorEvent, Heartbeat, Note, Reminder, Task, User, UserList
from smartday.services import metrics

WORKER = "worker"


async def write_heartbeat(session: AsyncSession, name: str, now: dt.datetime, data: dict[str, Any]) -> None:
    await session.merge(Heartbeat(name=name, at=now, data=data))


async def _count(session: AsyncSession, model: type, *where: Any) -> int:
    return int((await session.execute(select(func.count()).select_from(model).where(*where))).scalar_one())


@dataclass
class Overview:
    users: int
    active_day: int
    active_week: int
    new_week: int
    blocked: int
    tasks: int
    reminders_active: int
    notes: int
    lists: int
    today: dict[str, int] = field(default_factory=dict)
    week: dict[str, int] = field(default_factory=dict)


async def overview(session: AsyncSession, now: dt.datetime) -> Overview:
    day, week = now - dt.timedelta(days=1), now - dt.timedelta(days=7)
    return Overview(
        users=await _count(session, User),
        active_day=await _count(session, User, User.last_active_at >= day),
        active_week=await _count(session, User, User.last_active_at >= week),
        new_week=await _count(session, User, User.created_at >= week),
        blocked=await _count(session, User, User.is_blocked.is_(True)),
        tasks=await _count(session, Task),
        reminders_active=await _count(session, Reminder, Reminder.status == "active"),
        notes=await _count(session, Note),
        lists=await _count(session, UserList),
        today=await metrics.totals(session, now.date()),
        week=await metrics.totals(session, (now - dt.timedelta(days=6)).date()),
    )


@dataclass
class SystemStatus:
    db_ok: bool
    db_ms: float
    ai_provider: str
    ai_ready: bool
    voice_provider: str
    voice_ready: bool
    demo_mode: bool
    worker_seen: dt.datetime | None
    worker_age_s: float | None
    worker_data: dict[str, Any]
    queue_due: int
    queue_oldest_s: float
    queue_paused: int
    queue_upcoming_hour: int
    digests_due: int

    @property
    def worker_ok(self) -> bool:
        return self.worker_age_s is not None and self.worker_age_s < 180


async def system(session: AsyncSession, settings: Settings, now: dt.datetime) -> SystemStatus:
    started = time.perf_counter()
    try:
        await session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    db_ms = (time.perf_counter() - started) * 1000

    ai_key = {
        "claude": settings.anthropic_api_key.get_secret_value(),
        "openai": settings.openai_api_key.get_secret_value(),
    }.get(settings.ai_provider, "")
    hb = await session.get(Heartbeat, WORKER)
    due = Reminder.status == "active", Reminder.next_run_at <= now
    oldest = (await session.execute(select(func.min(Reminder.next_run_at)).where(*due))).scalar_one_or_none()
    if oldest is not None and oldest.tzinfo is None:
        oldest = oldest.replace(tzinfo=dt.UTC)
    digests_due = await _count(
        session, User,
        or_(User.next_morning_at <= now, User.next_evening_at <= now, User.next_weekly_at <= now),
    )
    return SystemStatus(
        db_ok=db_ok,
        db_ms=db_ms,
        ai_provider=settings.ai_provider,
        ai_ready=settings.ai_provider != "none" and bool(ai_key),
        voice_provider=settings.voice_provider,
        voice_ready=settings.voice_provider != "none" and bool(settings.openai_api_key.get_secret_value()),
        demo_mode=settings.demo_mode,
        worker_seen=hb.at if hb else None,
        worker_age_s=(now - hb.at).total_seconds() if hb else None,
        worker_data=dict(hb.data) if hb else {},
        queue_due=await _count(session, Reminder, *due),
        queue_oldest_s=(now - oldest).total_seconds() if oldest else 0.0,
        queue_paused=await _count(session, Reminder, Reminder.status == "paused"),
        queue_upcoming_hour=await _count(
            session, Reminder, Reminder.status == "active",
            Reminder.next_run_at > now, Reminder.next_run_at <= now + dt.timedelta(hours=1),
        ),
        digests_due=digests_due,
    )


@dataclass
class ErrorGroup:
    source: str
    kind: str
    place: str
    count: int
    last: dt.datetime


async def errors(session: AsyncSession, now: dt.datetime, hours: int = 24, limit: int = 12) -> tuple[int, list[ErrorGroup]]:
    since = now - dt.timedelta(hours=hours)
    total = await _count(session, ErrorEvent, ErrorEvent.at >= since)
    rows = await session.execute(
        select(ErrorEvent.source, ErrorEvent.kind, ErrorEvent.place, func.count(), func.max(ErrorEvent.at))
        .where(ErrorEvent.at >= since)
        .group_by(ErrorEvent.source, ErrorEvent.kind, ErrorEvent.place)
        .order_by(func.max(ErrorEvent.at).desc())
        .limit(limit)
    )
    groups = []
    for source, kind, place, count, last in rows:
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=dt.UTC)
        groups.append(ErrorGroup(source, kind, place, int(count), last))
    return total, groups
