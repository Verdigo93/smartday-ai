"""Anonymous usage counters and error log for the admin panel.

Only names and counts are stored: no user ids, no texts. ``incr`` is an atomic
upsert (PostgreSQL and SQLite both support ``ON CONFLICT``).
"""

from __future__ import annotations

import datetime as dt
import logging

from sqlalchemy import delete, func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.db.models import ErrorEvent, Metric

log = logging.getLogger(__name__)

# Known counter names (kept short: they are shown in the admin panel as-is)
TASK_CREATED = "task_created"
REMINDER_CREATED = "reminder_created"
NOTE_CREATED = "note_created"
LIST_ITEMS = "list_items_added"
AI_REQUEST = "ai_request"
AI_FALLBACK = "ai_fallback"
VOICE = "voice"
REMINDER_SENT = "reminder_sent"
DIGEST_SENT = "digest_sent"
STATS_VIEWED = "stats_viewed"
EXPORT = "export"
ACCOUNT_DELETED = "account_deleted"
DEMO_SEEDED = "demo_seeded"
DEMO_PURGED = "demo_purged"

MAX_ERROR_ROWS = 1000


async def incr(session: AsyncSession, name: str, n: int = 1, now: dt.datetime | None = None) -> None:
    if n <= 0:
        return
    day = (now or dt.datetime.now(dt.UTC)).date()
    dialect = session.bind.dialect.name if session.bind is not None else "sqlite"
    ins = postgresql.insert(Metric) if dialect == "postgresql" else sqlite.insert(Metric)
    stmt = ins.values(day=day, name=name, count=n).on_conflict_do_update(
        index_elements=[Metric.day, Metric.name], set_={"count": Metric.count + n}
    )
    await session.execute(stmt)


async def totals(session: AsyncSession, since: dt.date, until: dt.date | None = None) -> dict[str, int]:
    q = select(Metric.name, func.sum(Metric.count)).where(Metric.day >= since)
    if until is not None:
        q = q.where(Metric.day <= until)
    rows = await session.execute(q.group_by(Metric.name))
    return {name: int(total or 0) for name, total in rows}


async def record_error(session: AsyncSession, source: str, kind: str, place: str) -> None:
    session.add(ErrorEvent(source=source[:16], kind=kind[:80], place=place[:80]))
    await session.flush()
    # keep the table small
    newest = (await session.execute(select(func.max(ErrorEvent.id)))).scalar_one_or_none()
    if newest and newest % 100 == 0:
        await session.execute(delete(ErrorEvent).where(ErrorEvent.id <= newest - MAX_ERROR_ROWS))
