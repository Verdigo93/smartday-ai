"""Per-user daily limit on AI requests (keeps API costs predictable)."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.db.models import AiUsage, User
from smartday.parsing.recurrence import local_now
from smartday.services import metrics


async def _row(session: AsyncSession, user: User, now: dt.datetime) -> AiUsage:
    day = local_now(user.timezone, now).date()
    q = select(AiUsage).where(AiUsage.user_id == user.id, AiUsage.day == day).with_for_update()
    row = (await session.execute(q)).scalar_one_or_none()
    if row is None:
        row = AiUsage(user_id=user.id, day=day, requests=0, limit_notified=False)
        session.add(row)
        await session.flush()
    return row


async def try_consume(session: AsyncSession, user: User, limit: int, now: dt.datetime | None = None) -> bool:
    """Count one AI request. Returns False (and counts nothing) once today's limit is reached."""
    row = await _row(session, user, now or dt.datetime.now(dt.UTC))
    if row.requests >= limit:
        return False
    row.requests += 1
    await session.flush()
    await metrics.incr(session, metrics.AI_REQUEST, now=now)
    return True


async def should_notify(session: AsyncSession, user: User, now: dt.datetime | None = None) -> bool:
    """True only the first time today, so the "limit reached" notice is not repeated."""
    row = await _row(session, user, now or dt.datetime.now(dt.UTC))
    if row.limit_notified:
        return False
    row.limit_notified = True
    await session.flush()
    return True


async def used_today(session: AsyncSession, user: User, now: dt.datetime | None = None) -> int:
    return (await _row(session, user, now or dt.datetime.now(dt.UTC))).requests
