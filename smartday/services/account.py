"""The user's own data: export (JSON / CSV / iCalendar) and deletion of everything.

Every query here is scoped to one user id. Shared lists: a user exports the
lists they can open (own and joined); deleting the account deletes the lists
they own for every member and removes them from lists of other people.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import zipfile
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.db.models import FsmRecord, ListItem, ListMember, Note, Reminder, Task, User, UserList
from smartday.parsing.recurrence import to_local
from smartday.repositories import ListRepository, NoteRepository, ReminderRepository, TaskRepository
from smartday.services import metrics

APP = "SmartDay AI"
TASK_FIELDS = ["id", "title", "category", "priority", "due_at", "all_day", "done", "done_at", "created_at"]


def _iso(value: dt.datetime | None) -> str | None:
    return value.astimezone(dt.UTC).isoformat(timespec="seconds") if value else None


# ------------------------------------------------------------------ collect
@dataclass
class UserData:
    user: User
    tasks: list[Task]
    reminders: list[Reminder]
    notes: list[Note]
    lists: list[tuple[UserList, list[ListItem]]]


async def collect(session: AsyncSession, user: User) -> UserData:
    lists_repo = ListRepository(session, user.id)
    lists = [(lst, await lists_repo.items(lst.id)) for lst in await lists_repo.all()]
    return UserData(
        user=user,
        tasks=await TaskRepository(session, user.id).list(order_by=[Task.id]),
        reminders=await ReminderRepository(session, user.id).list(order_by=[Reminder.id]),
        notes=await NoteRepository(session, user.id).list(order_by=[Note.id]),
        lists=lists,
    )


def _task(t: Task) -> dict[str, Any]:
    return {
        "id": t.id, "title": t.title, "category": t.category, "priority": t.priority,
        "due_at": _iso(t.due_at), "all_day": t.all_day, "done": t.done,
        "done_at": _iso(t.done_at), "created_at": _iso(t.created_at),
    }


def _reminder(r: Reminder) -> dict[str, Any]:
    return {
        "id": r.id, "text": r.text, "next_run_at": _iso(r.next_run_at), "status": r.status,
        "repeat_rule": r.rrule, "task_id": r.task_id, "created_at": _iso(r.created_at),
    }


def _note(n: Note) -> dict[str, Any]:
    return {"id": n.id, "text": n.text, "created_at": _iso(n.created_at)}


# ------------------------------------------------------------------ JSON
def to_json(data: UserData, now: dt.datetime) -> bytes:
    u = data.user
    doc = {
        "app": APP,
        "exported_at": _iso(now),
        "profile": {
            "language": u.language,
            "timezone": u.timezone,
            "quiet_hours": (
                f"{u.quiet_start:%H:%M}-{u.quiet_end:%H:%M}" if u.quiet_start and u.quiet_end else None
            ),
            "morning_digest": f"{u.morning_at:%H:%M}" if u.morning_at else None,
            "evening_digest": f"{u.evening_at:%H:%M}" if u.evening_at else None,
            "weekly_digest": u.weekly_digest,
            "created_at": _iso(u.created_at),
        },
        "tasks": [_task(t) for t in data.tasks],
        "reminders": [_reminder(r) for r in data.reminders],
        "notes": [_note(n) for n in data.notes],
        "lists": [
            {
                "id": lst.id,
                "title": lst.title,
                "owned": lst.owner_id == u.id,
                "items": [{"text": i.text, "checked": i.checked, "created_at": _iso(i.created_at)} for i in items],
            }
            for lst, items in data.lists
        ],
    }
    return json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")


# ------------------------------------------------------------------ CSV (zip)
def _csv(rows: list[dict[str, Any]], header: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=header, extrasaction="ignore")
    w.writeheader()
    for row in rows:
        w.writerow({k: _safe_cell(v) for k, v in row.items()})
    return buf.getvalue().encode("utf-8-sig")  # BOM: Excel opens UTF-8 correctly


def _safe_cell(v: Any) -> Any:
    """Neutralise spreadsheet formulas (CSV injection) in user-typed text."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def to_csv_zip(data: UserData) -> bytes:
    items = [
        {"list": lst.title, "text": i.text, "checked": i.checked, "created_at": _iso(i.created_at)}
        for lst, its in data.lists
        for i in its
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("tasks.csv", _csv([_task(t) for t in data.tasks], TASK_FIELDS))
        z.writestr("reminders.csv", _csv([_reminder(r) for r in data.reminders], [
            "id", "text", "next_run_at", "status", "repeat_rule", "task_id", "created_at"]))
        z.writestr("notes.csv", _csv([_note(n) for n in data.notes], ["id", "text", "created_at"]))
        z.writestr("list_items.csv", _csv(items, ["list", "text", "checked", "created_at"]))
    return buf.getvalue()


# ------------------------------------------------------------------ iCalendar
def _ics_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> list[str]:
    """RFC 5545: lines longer than 75 octets continue on the next line after a space."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    out.append(cur.decode("utf-8"))
    return [out[0], *(" " + x for x in out[1:])]


def to_ics(data: UserData, now: dt.datetime) -> bytes:
    """Unfinished dated tasks and active reminders as calendar events.

    Times use the user's IANA time zone via TZID (Google Calendar, Apple
    Calendar and Outlook resolve IANA names); recurring reminders keep their
    RRULE, so they repeat in the calendar too.
    """
    tz = data.user.timezone
    stamp = f"{now.astimezone(dt.UTC):%Y%m%dT%H%M%SZ}"
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{APP}//Export//EN",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{APP}", f"X-WR-TIMEZONE:{tz}",
    ]

    def event(uid: str, summary: str, start: dt.datetime, all_day: bool, rrule: str | None, alarm: bool) -> None:
        local = to_local(start, tz)
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}@smartday", f"DTSTAMP:{stamp}", f"SUMMARY:{_ics_text(summary)}"])
        if all_day:
            lines.append(f"DTSTART;VALUE=DATE:{local:%Y%m%d}")
            lines.append(f"DTEND;VALUE=DATE:{local + dt.timedelta(days=1):%Y%m%d}")
        else:
            lines.append(f"DTSTART;TZID={tz}:{local:%Y%m%dT%H%M%S}")
            lines.append("DURATION:PT30M")
        if rrule:
            lines.extend(ln for ln in rrule.splitlines() if ln.startswith("RRULE:"))
        if alarm:
            lines.extend(["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_text(summary)}",
                          "TRIGGER:PT0M", "END:VALARM"])
        lines.append("END:VEVENT")

    for t in data.tasks:
        if t.due_at is not None and not t.done:
            event(f"task-{t.id}", t.title, t.due_at, t.all_day, None, alarm=False)
    for r in data.reminders:
        if r.status == "active":
            event(f"reminder-{r.id}", r.text, r.next_run_at, False, r.rrule, alarm=True)
    lines.append("END:VCALENDAR")
    folded = [part for line in lines for part in _fold(line)]
    return ("\r\n".join(folded) + "\r\n").encode("utf-8")


# ------------------------------------------------------------------ delete
@dataclass
class Counts:
    tasks: int
    reminders: int
    notes: int
    lists: int
    shared_lists: int  # own lists that other people have joined

    @property
    def total(self) -> int:
        return self.tasks + self.reminders + self.notes + self.lists


async def counts(session: AsyncSession, user: User) -> Counts:
    lists = ListRepository(session, user.id)
    shared = await session.execute(
        select(func.count(func.distinct(ListMember.list_id)))
        .join(UserList, UserList.id == ListMember.list_id)
        .where(UserList.owner_id == user.id, ListMember.user_id != user.id)
    )
    return Counts(
        tasks=await TaskRepository(session, user.id).count(),
        reminders=await ReminderRepository(session, user.id).count(Reminder.status == "active"),
        notes=await NoteRepository(session, user.id).count(),
        lists=await lists.owned_count(),
        shared_lists=int(shared.scalar_one()),
    )


async def delete_everything(
    session: AsyncSession, user_id: int, now: dt.datetime | None = None, *, count_metric: bool = True
) -> None:
    """Remove the user row; the database cascades to all their data.

    Items they added to other people's lists stay (they belong to that list),
    but the link to the author is removed. FSM dialog state is removed too.
    """
    await session.execute(update(ListItem).where(ListItem.added_by == user_id).values(added_by=None))
    await session.execute(delete(FsmRecord).where(FsmRecord.key.like(f"%:{user_id}")))
    # ON DELETE CASCADE removes tasks, reminders, notes, owned lists (with their items and
    # members), memberships, undo log and AI usage rows
    await session.execute(delete(User).where(User.id == user_id))
    if count_metric:
        await metrics.incr(session, metrics.ACCOUNT_DELETED, now=now)
    session.expunge_all()
