"""Screen renderers: each returns (text, inline keyboard). Shared by handlers."""

from __future__ import annotations

import datetime as dt

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.db.models import Reminder, Task, User, UserList
from smartday.i18n import Translator, esc, progress_bar
from smartday.parsing.recurrence import local_now, to_local, to_utc
from smartday.repositories import ListRepository, ReminderRepository
from smartday.services.lists import ListService
from smartday.services.notes import NoteService
from smartday.services.reminders import ReminderService
from smartday.services.tasks import TaskService

Screen = tuple[str, InlineKeyboardMarkup]


async def show(event: Message | CallbackQuery, screen: Screen) -> None:
    """Edit the message for button presses (keeps the chat clean), send otherwise."""
    text, markup = screen
    if isinstance(event, CallbackQuery) and isinstance(event.message, Message):
        try:
            await event.message.edit_text(text, reply_markup=markup)
        except TelegramBadRequest as e:
            if "not modified" not in str(e):
                await event.message.answer(text, reply_markup=markup)
        await event.answer()
    elif isinstance(event, CallbackQuery):
        await event.answer()
    else:
        await event.answer(text, reply_markup=markup)


def due_text(tr: Translator, task: Task, user: User, now_local: dt.datetime) -> str | None:
    if task.due_at is None:
        return None
    local = to_local(task.due_at, user.timezone)
    return tr.when(local, now_local, with_time=not task.all_day)


# ------------------------------------------------------------------ day
async def day(session: AsyncSession, user: User, tr: Translator, now: dt.datetime | None = None) -> Screen:
    now = now or dt.datetime.now(dt.UTC)
    nl = local_now(user.timezone, now)
    start = to_utc(dt.datetime.combine(nl.date(), dt.time()), user.timezone)
    end = to_utc(dt.datetime.combine(nl.date() + dt.timedelta(days=1), dt.time()), user.timezone)
    tasks = await TaskService(session, user).for_day(start, end)
    rems = await ReminderRepository(session, user.id).list(
        Reminder.status == "active", Reminder.next_run_at >= now, Reminder.next_run_at < end,
        Reminder.task_id.is_(None), order_by=[Reminder.next_run_at],
    )
    title = tr("day.title", date=f"{tr.word('wd_long', nl.weekday())}, {tr.date(nl.date(), weekday=False)}")
    lines = [title]
    if not tasks and not rems:
        lines.append("\n" + tr("day.empty"))
        return "\n".join(lines), K.kb([[K.btn(tr("btn.new_task"), K.QuickCb(a="newtask"), "primary")], K.back_row(tr)])
    done = sum(1 for t in tasks if t.done)
    if tasks:
        lines.append(tr("day.progress", bar=progress_bar(done, len(tasks)), done=done, total=len(tasks)))
        lines.append("\n" + tr("day.tasks"))
        for t in tasks:
            mark = "✅" if t.done else "⬜"
            extra = ""
            if t.due_at is not None and not t.done:
                if t.due_at < start:
                    extra = f" · <i>{tr('day.overdue')}</i>"
                elif not t.all_day:
                    extra = f" · {to_local(t.due_at, user.timezone):%H:%M}"
            lines.append(f"{mark} {esc(t.title)}{extra}")
    if rems:
        lines.append("\n" + tr("day.reminders"))
        for r in rems:
            lines.append(f"⏰ {to_local(r.next_run_at, user.timezone):%H:%M} · {esc(r.text)}")
    rows = [
        [K.btn(("✅ " if t.done else "⬜ ") + t.title[:28], K.TaskCb(a="reopen" if t.done else "done", id=t.id, v="day"))]
        for t in tasks[:10]
    ]
    rows.append([K.btn(tr("btn.new_task"), K.QuickCb(a="newtask"), "primary"), K.btn("🔄", K.Nav(to="day"))])
    rows.append(K.back_row(tr))
    return "\n".join(lines), K.kb(rows)


# ------------------------------------------------------------------ tasks
async def tasks(session: AsyncSession, user: User, tr: Translator, page: int = 0) -> Screen:
    svc = TaskService(session, user)
    total = await svc.count_active()
    if total == 0:
        return tr("tasks.empty"), K.tasks_list(tr, [], [], 0, 0)
    page = max(0, min(page, (total - 1) // K.PAGE))
    items = await svc.active(limit=K.PAGE, offset=page * K.PAGE)
    nl = local_now(user.timezone)
    labels = [K.task_label(t, due_text(tr, t, user, nl)) for t in items]
    return tr("tasks.title", n=total), K.tasks_list(tr, items, labels, page, total)


async def done_tasks(session: AsyncSession, user: User, tr: Translator, page: int = 0) -> Screen:
    svc = TaskService(session, user)
    total = await svc.count_completed()
    page = max(0, min(page, max(total - 1, 0) // K.PAGE))
    items = await svc.completed(limit=K.PAGE, offset=page * K.PAGE)
    labels = [K.task_label(t, None) for t in items]
    return tr("tasks.done_title", n=total), K.tasks_list(tr, items, labels, page, total, done_view=True)


async def task_card(session: AsyncSession, user: User, tr: Translator, task: Task, page: int = 0) -> Screen:
    nl = local_now(user.timezone)
    rems = await ReminderRepository(session, user.id).list(
        Reminder.task_id == task.id, Reminder.status == "active", order_by=[Reminder.next_run_at]
    )
    text = tr(
        "tasks.card",
        prio=K.PRIO_EMOJI.get(task.priority, ""),
        title=esc(task.title),
        cat=f"{K.CAT_EMOJI.get(task.category, '')} {tr('cat.' + task.category)}",
        prio_name=tr(f"prio.{task.priority}"),
        due=due_text(tr, task, user, nl) or tr("tasks.no_due"),
        status=tr("tasks.status_done") if task.done else tr("tasks.status_open"),
    )
    if rems and not task.done:
        text += "\n" + tr("tasks.reminder", when=tr.when(to_local(rems[0].next_run_at, user.timezone), nl))
    return text, K.task_card(tr, task, page)


# ------------------------------------------------------------------ reminders
def reminder_label(tr: Translator, r: Reminder, user: User, nl: dt.datetime) -> str:
    when = tr.when(to_local(r.next_run_at, user.timezone), nl)
    text = r.text if len(r.text) <= 32 else r.text[:31] + "…"
    return f"{'🔁' if r.rrule else '⏰'} {when} · {text}"


async def reminders(session: AsyncSession, user: User, tr: Translator, page: int = 0) -> Screen:
    svc = ReminderService(session, user)
    total = await svc.count_active()
    if total == 0:
        return tr("rems.empty"), K.reminders_list(tr, [], [], 0, 0)
    page = max(0, min(page, (total - 1) // K.PAGE))
    items = await svc.active(limit=K.PAGE, offset=page * K.PAGE)
    nl = local_now(user.timezone)
    return tr("rems.title", n=total), K.reminders_list(tr, items, [reminder_label(tr, r, user, nl) for r in items], page, total)


def reminder_card(tr: Translator, user: User, r: Reminder) -> Screen:
    nl = local_now(user.timezone)
    repeat = tr("rems.repeat", rule=esc(tr.rule(r.rrule))) if r.rrule else ""
    text = tr("rems.card", text=esc(r.text), when=tr.when(to_local(r.next_run_at, user.timezone), nl), repeat=repeat)
    return text, K.reminder_card(tr, r)


# ------------------------------------------------------------------ lists
async def lists(session: AsyncSession, user: User, tr: Translator) -> Screen:
    svc = ListService(session, user)
    await svc.ensure_default(tr("lists.default"))
    all_lists = await svc.all()
    repo = ListRepository(session, user.id)
    counts = []
    for lst in all_lists:
        items = await repo.items(lst.id)
        counts.append(f"({sum(1 for i in items if not i.checked)})" if items else "")
    return tr("lists.title"), K.lists_overview(tr, all_lists, counts)


async def list_view(session: AsyncSession, user: User, tr: Translator, lst: UserList, page: int = 0) -> Screen:
    repo = ListRepository(session, user.id)
    items = await repo.items(lst.id)
    members = await repo.members(lst.id)
    shared = tr("lists.shared", n=len(members)) if len(members) > 1 else ""
    if items:
        checked = sum(1 for i in items if i.checked)
        text = tr("lists.view", title=esc(lst.title), shared=shared, bar=f"{progress_bar(checked, len(items))} ({checked}/{len(items)})")
    else:
        text = tr("lists.view_empty", title=esc(lst.title), shared=shared)
    page = max(0, min(page, max(len(items) - 1, 0) // K.ITEMS_PAGE))
    return text, K.list_view(tr, lst, items, page, lst.owner_id == user.id)


# ------------------------------------------------------------------ notes
async def notes(session: AsyncSession, user: User, tr: Translator, page: int = 0) -> Screen:
    svc = NoteService(session, user)
    total = await svc.count()
    if total == 0:
        return tr("notes.empty"), K.notes_list(tr, [], 0, 0)
    page = max(0, min(page, (total - 1) // K.PAGE))
    items = await svc.page(K.PAGE, page * K.PAGE)
    return tr("notes.title", n=total), K.notes_list(tr, items, page, total)


# ------------------------------------------------------------------ settings
def quiet_text(tr: Translator, user: User) -> str:
    if user.quiet_start is None or user.quiet_end is None:
        return tr("set.quiet_off")
    return f"{user.quiet_start:%H:%M}–{user.quiet_end:%H:%M}"


def settings(tr: Translator, user: User) -> Screen:
    text = tr(
        "set.title",
        lang=tr("lang.name"),
        tz=user.timezone,
        now=f"{local_now(user.timezone):%H:%M}",
        quiet=quiet_text(tr, user),
    )
    return text, K.settings_kb(tr)


def menu(tr: Translator) -> Screen:
    return tr("menu.title"), K.inline_menu(tr)
