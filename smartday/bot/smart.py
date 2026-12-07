"""Turn free text into a task / reminder using the offline parser.

Used by quick-add, "new task", "new reminder" and (in stage 2) by the AI layer.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import InlineKeyboardMarkup
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.db.models import User
from smartday.i18n import Translator, esc
from smartday.parsing.dates import parse
from smartday.parsing.recurrence import local_now, to_utc
from smartday.services.errors import InvalidInput
from smartday.services.reminders import ReminderService
from smartday.services.tasks import TaskService

REMINDER_PREFIXES = ("нагадай", "нагадайте", "нагадування", "напомни", "напомните", "напоминание", "remind", "reminder")


@dataclass
class Outcome:
    text: str
    markup: InlineKeyboardMarkup | None = None
    state: State | None = None
    data: dict[str, Any] = field(default_factory=dict)

    async def apply_state(self, state: FSMContext) -> None:
        await state.set_state(self.state)
        await state.set_data(self.data)


def looks_like_reminder(raw: str) -> bool:
    return raw.strip().lower().startswith(REMINDER_PREFIXES)


def _iso(d: dt.datetime | None) -> str | None:
    return d.isoformat() if d else None


async def from_text(
    session: AsyncSession, user: User, tr: Translator, raw: str, kind: str = "auto", now: dt.datetime | None = None
) -> Outcome:
    """kind: 'auto' (guess), 'task' or 'rem'."""
    now = now or dt.datetime.now(dt.UTC)
    p = parse(raw, local_now(user.timezone, now))
    title = p.text or raw.strip()
    if kind == "auto" and looks_like_reminder(raw):
        kind = "rem"

    if not p.found:
        if kind == "task":
            task = await TaskService(session, user).create(title, now=now)
            return Outcome(tr("tasks.created", title=esc(task.title)), K.created(tr, [K.btn(tr("btn.open_task"), K.TaskCb(a="open", id=task.id))]))
        if kind == "rem":
            today = local_now(user.timezone, now).date()
            return Outcome(
                tr("rems.pick_date", text=esc(title)),
                K.calendar_kb(tr, today.year, today.month, today),
                data={"cal": {"target": "rem", "text": title}},
            )
        return Outcome(tr("quick.what", text=esc(raw[:300])), K.quick_actions(tr), data={"pending": raw})

    if p.ambiguous_alt is not None and p.when is not None:
        return Outcome(
            tr("rems.ampm", text=esc(title)),
            K.ampm(tr, f"{p.when:%H:%M}", f"{p.ambiguous_alt:%H:%M}"),
            data={
                "amb": {
                    "title": title, "kind": kind,
                    "a": _iso(p.when), "b": _iso(p.ambiguous_alt),
                    "ra": p.rrule, "rb": p.ambiguous_alt_rrule,
                }
            },
        )
    assert p.when is not None
    return await finalize(session, user, tr, title, p.when, p.rrule, p.has_time, kind, now)


async def finalize(
    session: AsyncSession,
    user: User,
    tr: Translator,
    title: str,
    when: dt.datetime,
    rrule: str | None,
    has_time: bool,
    kind: str,
    now: dt.datetime,
) -> Outcome:
    nl = local_now(user.timezone, now)
    if rrule:
        rem = await ReminderService(session, user).create(title, when, rrule, now=now)
        return Outcome(
            tr("rems.created_rule", text=esc(rem.text), rule=esc(tr.rule(rrule)), when=tr.when(when, nl)),
            K.created(tr),
        )
    if not has_time:
        if kind == "rem":
            return Outcome(
                tr("tasks.pick_time", date=tr.date(when.date(), nl.date())),
                K.time_picker(tr, when.date(), allow_no_time=False),
                data={"cal": {"target": "rem", "text": title}},
            )
        task = await TaskService(session, user).create(
            title, due_local=dt.datetime.combine(when.date(), dt.time()), all_day=True, now=now
        )
        return Outcome(
            tr("tasks.created_date", title=esc(task.title), when=tr.date(when.date(), nl.date())),
            K.time_picker(tr, when.date(), allow_no_time=True),
            data={"cal": {"target": "task", "id": task.id}},
        )
    if to_utc(when, user.timezone) <= now:
        raise InvalidInput("err.in_past")
    if kind == "rem":
        rem = await ReminderService(session, user).create(title, when, now=now)
        return Outcome(tr("rems.created", text=esc(rem.text), when=tr.when(when, nl)), K.created(tr))
    task = await TaskService(session, user).create(title, due_local=when, remind=True, now=now)
    return Outcome(
        tr("tasks.created_due", title=esc(task.title), when=tr.when(when, nl)),
        K.created(tr, [K.btn(tr("btn.open_task"), K.TaskCb(a="open", id=task.id))]),
    )
