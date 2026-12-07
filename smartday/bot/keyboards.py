"""Keyboards. Inline keyboards use Bot API 9.4+ button ``style`` for colour accents."""

from __future__ import annotations

import calendar
import datetime as dt
from collections.abc import Sequence

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup, WebAppInfo

from smartday.bot.callbacks import (
    AdminCb,
    CalCb,
    DataCb,
    DemoCb,
    DigCb,
    ItemCb,
    ListCb,
    Nav,
    NoteCb,
    QuickCb,
    RemCb,
    SetCb,
    StatsCb,
    TaskCb,
    UndoCb,
)
from smartday.db.models import ListItem, Note, Reminder, Task, UserList
from smartday.i18n import LOCALES, Translator
from smartday.services.tasks import CATEGORIES

CAT_EMOJI = {"work": "💼", "personal": "👤", "home": "🏠", "health": "❤️", "study": "📚", "shopping": "🛒", "other": "📌"}
PRIO_EMOJI = {3: "🔴", 2: "🟡", 1: "🟢"}
PAGE = 8
TIMEZONES = (
    "Europe/Kyiv", "Europe/Warsaw", "Europe/Berlin", "Europe/London",
    "America/New_York", "America/Chicago", "America/Los_Angeles", "Asia/Dubai",
)
QUIET_PRESETS = ("22:00-07:00", "23:00-08:00", "00:00-09:00")
MORNING_TIMES = ("06:00", "07:00", "08:00", "09:00", "10:00")
EVENING_TIMES = ("18:00", "19:00", "20:00", "21:00", "22:00")

Row = list[InlineKeyboardButton]


def btn(text: str, cb: object, style: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb.pack(), style=style)  # type: ignore[attr-defined]


def kb(rows: Sequence[Sequence[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows if r])


def back_row(tr: Translator, to: str = "menu", page: int = 0) -> Row:
    row = [btn(tr("btn.back"), Nav(to=to, page=page))]
    if to != "menu":
        row.append(btn(tr("btn.menu"), Nav(to="menu")))
    return row


def pager(tr: Translator, to: str, page: int, total: int, per_page: int = PAGE) -> Row:
    pages = max(1, -(-total // per_page))
    if pages == 1:
        return []
    row = []
    row.append(btn("◀️" if page > 0 else "·", Nav(to=to, page=page - 1) if page > 0 else CalCb(a="noop")))
    row.append(btn(f"{page + 1}/{pages}", CalCb(a="noop")))
    row.append(btn("▶️" if page < pages - 1 else "·", Nav(to=to, page=page + 1) if page < pages - 1 else CalCb(a="noop")))
    return row


# ------------------------------------------------------------------ main menu
MENU_SECTIONS = ("day", "tasks", "rems", "lists", "notes", "set")


def menu_label(lang: str, section: str) -> str:
    return LOCALES[lang][f"menu.{section}"]


def main_menu(tr: Translator) -> ReplyKeyboardMarkup:
    lb = lambda s: KeyboardButton(text=tr(f"menu.{s}"))  # noqa: E731
    return ReplyKeyboardMarkup(
        keyboard=[[lb("day"), lb("tasks")], [lb("rems"), lb("lists")], [lb("notes"), lb("set")]],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder=tr("menu.placeholder"),
    )


def menu_text_to_section() -> dict[str, str]:
    return {LOCALES[lang][f"menu.{s}"]: s for lang in LOCALES for s in MENU_SECTIONS}


def inline_menu(tr: Translator) -> InlineKeyboardMarkup:
    return kb(
        [
            [btn(tr("menu.day"), Nav(to="day")), btn(tr("menu.tasks"), Nav(to="tasks"))],
            [btn(tr("menu.rems"), Nav(to="rems")), btn(tr("menu.lists"), Nav(to="lists"))],
            [btn(tr("menu.notes"), Nav(to="notes")), btn(tr("menu.set"), Nav(to="set"))],
        ]
    )


def webapp(tr: Translator, url: str) -> InlineKeyboardMarkup:
    """Opens the Mini App; Telegram signs the user's data and passes it to the page."""
    return kb([[InlineKeyboardButton(text=tr("app.button"), web_app=WebAppInfo(url=url))]])


# ------------------------------------------------------------------ reminders
def reminder_fired(tr: Translator, rem_id: int) -> InlineKeyboardMarkup:
    return kb(
        [
            [btn(tr("btn.done"), RemCb(a="done", id=rem_id), "success")],
            [
                btn(tr("btn.s15"), RemCb(a="s15", id=rem_id)),
                btn(tr("btn.s60"), RemCb(a="s60", id=rem_id)),
                btn(tr("btn.tomorrow"), RemCb(a="tmr", id=rem_id)),
            ],
        ]
    )


def reminders_list(tr: Translator, rems: list[Reminder], labels: list[str], page: int, total: int) -> InlineKeyboardMarkup:
    rows: list[Row] = [[btn(label, RemCb(a="open", id=r.id))] for r, label in zip(rems, labels, strict=True)]
    rows.append(pager(tr, "rems", page, total))
    rows.append([btn(tr("btn.new_reminder"), QuickCb(a="newrem"), "primary")])
    rows.append(back_row(tr))
    return kb(rows)


def reminder_card(tr: Translator, rem: Reminder) -> InlineKeyboardMarkup:
    rows = [[btn(tr("btn.delete"), RemCb(a="del", id=rem.id), "danger")]]
    if rem.task_id:
        rows[0].insert(0, btn(tr("btn.open_task"), TaskCb(a="open", id=rem.task_id)))
    rows.append(back_row(tr, "rems"))
    return kb(rows)


def confirm(tr: Translator, yes: object, no: object) -> InlineKeyboardMarkup:
    return kb([[btn(tr("btn.yes_delete"), yes, "danger"), btn(tr("btn.cancel"), no)]])


# ------------------------------------------------------------------ tasks
def task_label(t: Task, when: str | None) -> str:
    mark = "✅" if t.done else PRIO_EMOJI.get(t.priority, "")
    title = t.title if len(t.title) <= 40 else t.title[:39] + "…"
    return f"{mark} {CAT_EMOJI.get(t.category, '')} {title}" + (f" · {when}" if when else "")


def tasks_list(tr: Translator, tasks: list[Task], labels: list[str], page: int, total: int, done_view: bool = False) -> InlineKeyboardMarkup:
    to = "done" if done_view else "tasks"
    rows: list[Row] = [[btn(label, TaskCb(a="open", id=t.id, page=page))] for t, label in zip(tasks, labels, strict=True)]
    rows.append(pager(tr, to, page, total))
    if done_view:
        rows.append(back_row(tr, "tasks"))
    else:
        rows.append([btn(tr("btn.new_task"), QuickCb(a="newtask"), "primary"), btn(tr("btn.completed"), Nav(to="done"))])
        rows.append(back_row(tr))
    return kb(rows)


def task_card(tr: Translator, task: Task, page: int = 0) -> InlineKeyboardMarkup:
    first = (
        btn(tr("btn.reopen"), TaskCb(a="reopen", id=task.id))
        if task.done
        else btn(tr("btn.done"), TaskCb(a="done", id=task.id), "success")
    )
    return kb(
        [
            [first, btn(tr("btn.date"), TaskCb(a="date", id=task.id))],
            [btn(tr("btn.category"), TaskCb(a="cat", id=task.id)), btn(tr("btn.priority"), TaskCb(a="prio", id=task.id))],
            [btn(tr("btn.rename"), TaskCb(a="rename", id=task.id)), btn(tr("btn.delete"), TaskCb(a="del", id=task.id), "danger")],
            back_row(tr, "done" if task.done else "tasks", page),
        ]
    )


def categories(tr: Translator, task_id: int) -> InlineKeyboardMarkup:
    buttons = [btn(f"{CAT_EMOJI[c]} {tr('cat.' + c)}", TaskCb(a="setcat", id=task_id, v=c)) for c in CATEGORIES]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([btn(tr("btn.back"), TaskCb(a="open", id=task_id))])
    return kb(rows)


def priorities(tr: Translator, task_id: int) -> InlineKeyboardMarkup:
    return kb(
        [
            [btn(f"{PRIO_EMOJI[p]} {tr(f'prio.{p}')}", TaskCb(a="setprio", id=task_id, v=str(p))) for p in (3, 2, 1)],
            [btn(tr("btn.back"), TaskCb(a="open", id=task_id))],
        ]
    )


# ------------------------------------------------------------------ lists
def lists_overview(tr: Translator, lists: list[UserList], counts: list[str]) -> InlineKeyboardMarkup:
    rows: list[Row] = [[btn(f"🛒 {lst.title} {c}", ListCb(a="open", id=lst.id))] for lst, c in zip(lists, counts, strict=True)]
    rows.append([btn(tr("btn.new_list"), ListCb(a="new"), "primary")])
    rows.append(back_row(tr))
    return kb(rows)


ITEMS_PAGE = 30


def list_view(tr: Translator, lst: UserList, items: list[ListItem], page: int, is_owner: bool) -> InlineKeyboardMarkup:
    chunk = items[page * ITEMS_PAGE : (page + 1) * ITEMS_PAGE]
    rows: list[Row] = []
    for i in range(0, len(chunk), 2):
        rows.append(
            [btn(("✅ " if it.checked else "⬜ ") + it.text[:30], ItemCb(a="tog", id=it.id, lid=lst.id, page=page)) for it in chunk[i : i + 2]]
        )
    pages = max(1, -(-len(items) // ITEMS_PAGE))
    if pages > 1:
        rows.append(
            [
                btn("◀️", ListCb(a="open", id=lst.id, page=max(page - 1, 0))),
                btn(f"{page + 1}/{pages}", CalCb(a="noop")),
                btn("▶️", ListCb(a="open", id=lst.id, page=min(page + 1, pages - 1))),
            ]
        )
    rows.append([btn(tr("btn.add_items"), ListCb(a="add", id=lst.id), "primary"), btn(tr("btn.clear_checked"), ListCb(a="clear", id=lst.id))])
    rows.append(
        [
            btn(tr("btn.share"), ListCb(a="share", id=lst.id)),
            btn(tr("btn.delete_list"), ListCb(a="del", id=lst.id), "danger")
            if is_owner
            else btn(tr("btn.leave_list"), ListCb(a="leave", id=lst.id), "danger"),
        ]
    )
    rows.append(back_row(tr, "lists"))
    return kb(rows)


def share_view(tr: Translator, list_id: int) -> InlineKeyboardMarkup:
    return kb([[btn(tr("btn.new_link"), ListCb(a="newlink", id=list_id))], [btn(tr("btn.back"), ListCb(a="open", id=list_id))]])


def pick_list(tr: Translator, lists: list[UserList]) -> InlineKeyboardMarkup:
    rows: list[Row] = [[btn(f"🛒 {lst.title}", QuickCb(a="tolist", v=str(lst.id)))] for lst in lists]
    rows.append([btn(tr("btn.cancel"), QuickCb(a="cancel"))])
    return kb(rows)


# ------------------------------------------------------------------ notes
def notes_list(tr: Translator, notes: list[Note], page: int, total: int) -> InlineKeyboardMarkup:
    rows: list[Row] = []
    for n in notes:
        first = n.text.strip().splitlines()[0] if n.text.strip() else "…"
        rows.append([btn("📝 " + (first if len(first) <= 40 else first[:39] + "…"), NoteCb(a="open", id=n.id, page=page))])
    rows.append(pager(tr, "notes", page, total))
    rows.append([btn(tr("btn.new_note"), NoteCb(a="new"), "primary")])
    rows.append(back_row(tr))
    return kb(rows)


def note_card(tr: Translator, note_id: int, page: int) -> InlineKeyboardMarkup:
    return kb([[btn(tr("btn.delete"), NoteCb(a="del", id=note_id, page=page), "danger")], back_row(tr, "notes", page)])


# ------------------------------------------------------------------ settings
def settings_kb(tr: Translator) -> InlineKeyboardMarkup:
    return kb(
        [
            [btn(tr("btn.language"), SetCb(a="lang")), btn(tr("btn.timezone"), SetCb(a="tz"))],
            [btn(tr("btn.quiet"), SetCb(a="quiet")), btn(tr("btn.digests"), DigCb(a="open"))],
            [btn(tr("btn.stats"), StatsCb(off=0)), btn(tr("btn.my_data"), DataCb(a="open"))],
            back_row(tr),
        ]
    )


def digests_kb(tr: Translator, weekly_on: bool) -> InlineKeyboardMarkup:
    state = tr("dig.on") if weekly_on else tr("dig.off")
    return kb(
        [
            [btn(tr("btn.dig_morning"), DigCb(a="m")), btn(tr("btn.dig_evening"), DigCb(a="e"))],
            [btn(tr("btn.dig_weekly", state=state), DigCb(a="w"))],
            [btn(tr("btn.back"), Nav(to="set"))],
        ]
    )


def digest_times(tr: Translator, kind: str) -> InlineKeyboardMarkup:
    times = MORNING_TIMES if kind == "m" else EVENING_TIMES
    action = "setm" if kind == "m" else "sete"
    rows: list[Row] = [[btn(t, DigCb(a=action, v=t.replace(":", ""))) for t in times]]  # ':' is the separator
    rows.append([btn(tr("btn.dig_off"), DigCb(a=action, v="off"))])
    rows.append([btn(tr("btn.back"), DigCb(a="open"))])
    return kb(rows)


def stats_nav(tr: Translator, off: int, can_back: bool) -> InlineKeyboardMarkup:
    row: Row = []
    if can_back:
        row.append(btn(tr("btn.prev_week"), StatsCb(off=off - 1)))
    if off < 0:
        row.append(btn(tr("btn.next_week"), StatsCb(off=off + 1)))
    rows = [row] if row else []
    rows.append([btn(tr("btn.back"), Nav(to="set"))])
    return kb(rows)


def open_day(tr: Translator) -> InlineKeyboardMarkup:
    return kb([[btn(tr("btn.open_day"), Nav(to="day"), "primary")]])


def open_stats(tr: Translator) -> InlineKeyboardMarkup:
    return kb([[btn(tr("btn.stats"), StatsCb(off=0))]])


def my_data(tr: Translator) -> InlineKeyboardMarkup:
    return kb(
        [
            [btn("JSON", DataCb(a="json")), btn("CSV", DataCb(a="csv")), btn(tr("btn.ics"), DataCb(a="ics"))],
            [btn(tr("btn.delete_all"), DataCb(a="del"), "danger")],
            [btn(tr("btn.back"), Nav(to="set"))],
        ]
    )


def confirm_delete_all(tr: Translator) -> InlineKeyboardMarkup:
    return kb([[btn(tr("btn.delete_all_ok"), DataCb(a="delok"), "danger")], [btn(tr("btn.cancel"), DataCb(a="open"))]])


def admin_nav(tr: Translator, current: str) -> InlineKeyboardMarkup:
    tabs = ("home", "usage", "system", "errors")
    row = [btn(("вЂў " if to == current else "") + tr(f"adm.tab_{to}"), AdminCb(to=to)) for to in tabs]
    return kb([row[:2], row[2:]])


def demo_confirm(tr: Translator) -> InlineKeyboardMarkup:
    return kb([[btn(tr("btn.demo_fill"), DemoCb(a="run"), "primary")], [btn(tr("btn.cancel"), QuickCb(a="cancel"))]])


def languages(back: bool = True, tr: Translator | None = None) -> InlineKeyboardMarkup:
    rows: list[Row] = [
        [btn("🇺🇦 Українська", SetCb(a="setlang", v="uk")), btn("🇬🇧 English", SetCb(a="setlang", v="en"))],
        [btn("Русский", SetCb(a="setlang", v="ru"))],
    ]
    if back and tr is not None:
        rows.append([btn(tr("btn.back"), Nav(to="set"))])
    return kb(rows)


def timezones(tr: Translator, back: bool = True) -> InlineKeyboardMarkup:
    buttons = [btn(tz.split("/")[-1].replace("_", " "), SetCb(a="settz", v=tz)) for tz in TIMEZONES]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([btn(tr("btn.tz_manual"), SetCb(a="tzman"))])
    if back:
        rows.append([btn(tr("btn.back"), Nav(to="set"))])
    return kb(rows)


def quiet(tr: Translator) -> InlineKeyboardMarkup:
    rows: list[Row] = [[btn(p.replace("-", "–"), SetCb(a="setquiet", v=p))] for p in QUIET_PRESETS]
    rows.append([btn(tr("btn.quiet_off"), SetCb(a="setquiet", v="off"))])
    rows.append([btn(tr("btn.back"), Nav(to="set"))])
    return kb(rows)


# ------------------------------------------------------------------ calendar
def calendar_kb(tr: Translator, year: int, month: int, today: dt.date, allow_no_date: bool = False) -> InlineKeyboardMarkup:
    rows: list[Row] = []
    prev_m = (year, month - 1) if month > 1 else (year - 1, 12)
    next_m = (year, month + 1) if month < 12 else (year + 1, 1)
    can_back = (year, month) > (today.year, today.month)
    rows.append(
        [
            btn("◀️", CalCb(a="nav", y=prev_m[0], m=prev_m[1]) if can_back else CalCb(a="noop")),
            btn(f"{tr.word('months', month - 1)} {year}", CalCb(a="noop")),
            btn("▶️", CalCb(a="nav", y=next_m[0], m=next_m[1])),
        ]
    )
    rows.append([btn(tr.word("wd_short", i), CalCb(a="noop")) for i in range(7)])
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(year, month):
        row = []
        for d in week:
            if d.month != month or d < today:
                row.append(btn(" ", CalCb(a="noop")))
            else:
                label = f"·{d.day}·" if d == today else str(d.day)
                row.append(btn(label, CalCb(a="day", y=d.year, m=d.month, d=d.day)))
        rows.append(row)
    last = [btn(tr("btn.cancel"), CalCb(a="cancel"))]
    if allow_no_date:
        last.insert(0, btn(tr("btn.no_date"), CalCb(a="nodate")))
    rows.append(last)
    return kb(rows)


TIME_PRESETS = ("08:00", "09:00", "10:00", "12:00", "14:00", "16:00", "18:00", "19:00", "20:00", "21:00")


def time_picker(tr: Translator, d: dt.date, allow_no_time: bool) -> InlineKeyboardMarkup:
    buttons = [btn(tp, CalCb(a="time", y=d.year, m=d.month, d=d.day, v=tp.replace(":", ""))) for tp in TIME_PRESETS]
    rows: list[Row] = [buttons[i : i + 5] for i in range(0, len(buttons), 5)]
    extra = [btn(tr("btn.type_time"), CalCb(a="type", y=d.year, m=d.month, d=d.day))]
    if allow_no_time:
        extra.append(btn(tr("btn.no_time"), CalCb(a="notime", y=d.year, m=d.month, d=d.day)))
    rows.append(extra)
    rows.append([btn(tr("btn.back"), CalCb(a="nav", y=d.year, m=d.month)), btn(tr("btn.cancel"), CalCb(a="cancel"))])
    return kb(rows)


# ------------------------------------------------------------------ quick add
def quick_actions(tr: Translator) -> InlineKeyboardMarkup:
    return kb(
        [
            [btn(tr("btn.as_task"), QuickCb(a="task"), "primary"), btn(tr("btn.as_reminder"), QuickCb(a="rem"))],
            [btn(tr("btn.as_note"), QuickCb(a="note")), btn(tr("btn.as_list"), QuickCb(a="list"))],
            [btn(tr("btn.cancel"), QuickCb(a="cancel"))],
        ]
    )


def ampm(tr: Translator, a: str, b: str) -> InlineKeyboardMarkup:
    return kb([[btn(a, QuickCb(a="ampm", v="a")), btn(b, QuickCb(a="ampm", v="b"))], [btn(tr("btn.cancel"), QuickCb(a="cancel"))]])


def created(tr: Translator, extra: Sequence[InlineKeyboardButton] = ()) -> InlineKeyboardMarkup:
    return kb([[btn(tr("btn.undo"), UndoCb()), *extra]])


def cancel_only(tr: Translator) -> InlineKeyboardMarkup:
    return kb([[btn(tr("btn.cancel"), QuickCb(a="cancel"))]])
