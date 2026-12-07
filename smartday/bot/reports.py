"""Rendering of digests and the statistics screen (text + keyboard)."""

from __future__ import annotations

import datetime as dt

from aiogram.types import InlineKeyboardMarkup
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.db.models import Task, User
from smartday.i18n import Translator, esc, progress_bar
from smartday.parsing.recurrence import local_now, to_local
from smartday.services import digests, stats

Screen = tuple[str, InlineKeyboardMarkup]
MAX_WEEKS_BACK = 12


def _task_line(tr: Translator, t: Task, user: User, with_date: bool = False) -> str:
    extra = ""
    if t.due_at is not None and not t.all_day:
        local = to_local(t.due_at, user.timezone)
        extra = f" · {tr.date(local.date(), weekday=False)}" if with_date else f" · {local:%H:%M}"
    elif t.due_at is not None and with_date:
        extra = f" · {tr.date(to_local(t.due_at, user.timezone).date(), weekday=False)}"
    return f"• {K.CAT_EMOJI.get(t.category, '')} {esc(t.title)}{extra}"


def _capped(tr: Translator, lines: list[str], limit: int = digests.MAX_LINES) -> list[str]:
    if len(lines) <= limit:
        return lines
    return [*lines[:limit], f"<i>{tr('dg.more', n=len(lines) - limit)}</i>"]


def week_range(tr: Translator, start: dt.date) -> str:
    end = start + dt.timedelta(days=6)
    return f"{tr.date(start, weekday=False)} – {tr.date(end, weekday=False)}"


# ------------------------------------------------------------------ digests
def morning(tr: Translator, user: User, plan: digests.MorningPlan) -> Screen:
    lines = [tr("dg.morning", date=f"{tr.word('wd_long', plan.date.weekday())}, {tr.date(plan.date, weekday=False)}")]
    if plan.tasks:
        lines += ["", tr("dg.today", n=len(plan.tasks))]
        lines += _capped(tr, [_task_line(tr, t, user) for t in plan.tasks])
    if plan.overdue:
        lines += ["", tr("dg.overdue", n=len(plan.overdue))]
        lines += _capped(tr, [_task_line(tr, t, user, with_date=True) for t in plan.overdue], 3)
    if plan.reminders:
        lines += ["", tr("dg.reminders")]
        lines += _capped(
            tr, [f"• {to_local(r.next_run_at, user.timezone):%H:%M} {esc(r.text)}" for r in plan.reminders]
        )
    return "\n".join(lines), K.open_day(tr)


def evening(tr: Translator, user: User, s: digests.EveningSummary) -> Screen:
    lines = [tr("dg.evening", date=tr.date(s.date, weekday=False)), "", tr("dg.done", n=s.done)]
    if s.left:
        lines += ["", tr("dg.left", n=len(s.left))]
        lines += _capped(tr, [_task_line(tr, t, user) for t in s.left], 5)
    if s.tomorrow:
        lines += ["", tr("dg.tomorrow", n=s.tomorrow)]
    if s.done and not s.left:
        cheer = "dg.cheer_all"
    elif s.done:
        cheer = "dg.cheer_some"
    elif s.left:
        cheer = "dg.cheer_none"
    else:
        cheer = ""
    if cheer:
        lines += ["", f"<i>{tr(cheer)}</i>"]
    return "\n".join(lines), K.open_day(tr)


def week_body(tr: Translator, st: stats.WeekStats) -> list[str]:
    diff = st.completed - st.prev_completed
    if diff > 0:
        trend = tr("stats.trend_up", n=diff)
    elif diff < 0:
        trend = tr("stats.trend_down", n=-diff)
    else:
        trend = tr("stats.trend_same")
    lines = [tr("stats.created", n=st.created), tr("stats.completed", n=st.completed, trend=trend)]
    if st.planned:
        lines.append(tr("stats.planned", bar=progress_bar(st.planned_done, st.planned)))
    lines.append(tr("stats.streak", n=st.streak))
    if st.overdue_now:
        lines.append(tr("stats.overdue", n=st.overdue_now))
    if st.notes:
        lines.append(tr("stats.notes", n=st.notes))
    if st.completed:
        top = max(st.per_day)
        lines += ["", tr("stats.by_day")]
        for i, n in enumerate(st.per_day):
            bar = "▇" * round(n / top * 8) if n else "·"
            lines.append(f"<code>{tr.word('wd_short', i):<3}{bar:<9}{n}</code>")
    if st.top_categories:
        cats = " · ".join(f"{K.CAT_EMOJI.get(c, '')} {tr('cat.' + c)} {n}" for c, n in st.top_categories)
        lines += ["", tr("stats.top", cats=cats)]
    return lines


def weekly(tr: Translator, st: stats.WeekStats) -> Screen:
    lines = [tr("dg.weekly", range=week_range(tr, st.start)), "", *week_body(tr, st)]
    return "\n".join(lines), K.open_stats(tr)


async def render_digest(session: AsyncSession, user: User, kind: str, now: dt.datetime) -> Screen | None:
    """The digest message, or None when there is nothing worth sending."""
    tr = Translator(user.language)
    if kind == "morning":
        plan = await digests.morning(session, user, now)
        return None if plan.is_empty else morning(tr, user, plan)
    if kind == "evening":
        summary = await digests.evening(session, user, now)
        return None if summary.is_empty else evening(tr, user, summary)
    st = await digests.weekly(session, user, now)
    return None if st.is_empty else weekly(tr, st)


# ------------------------------------------------------------------ /stats screen
async def stats_screen(
    session: AsyncSession, user: User, tr: Translator, off: int = 0, now: dt.datetime | None = None
) -> Screen:
    now = now or dt.datetime.now(dt.UTC)
    off = max(-MAX_WEEKS_BACK, min(0, off))
    start = stats.week_start(local_now(user.timezone, now).date(), off)
    st = await stats.week_stats(session, user, start, now)
    joined = stats.week_start(local_now(user.timezone, user.created_at).date())
    lines = [tr("stats.title", range=week_range(tr, start)), ""]
    lines += [tr("stats.empty")] if st.is_empty else week_body(tr, st)
    return "\n".join(lines), K.stats_nav(tr, off, can_back=start > joined and off > -MAX_WEEKS_BACK)
