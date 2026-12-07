"""Admin panel (/admin), only for Telegram ids listed in ADMIN_IDS.

Shows aggregated, anonymous figures only: counts, timings and error class
names. There is deliberately no way to open a user's tasks, notes or messages.
For everyone else /admin does not exist (the filter fails silently).
"""

from __future__ import annotations

import datetime as dt

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message, TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.bot import views
from smartday.bot.callbacks import AdminCb
from smartday.config import Settings
from smartday.i18n import Translator, esc
from smartday.services import admin, metrics

router = Router(name="admin")

USAGE_ORDER = (
    metrics.TASK_CREATED, metrics.REMINDER_CREATED, metrics.NOTE_CREATED, metrics.LIST_ITEMS,
    metrics.AI_REQUEST, metrics.AI_FALLBACK, metrics.VOICE, metrics.REMINDER_SENT, metrics.DIGEST_SENT,
    metrics.STATS_VIEWED, metrics.EXPORT, metrics.ACCOUNT_DELETED, metrics.DEMO_SEEDED, metrics.DEMO_PURGED,
)


async def is_admin(event: TelegramObject, settings: Settings) -> bool:
    user = getattr(event, "from_user", None)
    return user is not None and user.id in settings.admin_ids


router.message.filter(is_admin)
router.callback_query.filter(is_admin)


def age(tr: Translator, seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 120:
        return tr("adm.s", n=s)
    if s < 7200:
        return tr("adm.min", n=s // 60)
    return tr("adm.h", n=s // 3600)


async def home(session: AsyncSession, tr: Translator, now: dt.datetime) -> views.Screen:
    o = await admin.overview(session, now)
    text = tr(
        "adm.home", users=o.users, new_week=o.new_week, day=o.active_day, week=o.active_week,
        blocked=o.blocked, tasks=o.tasks, rems=o.reminders_active, notes=o.notes, lists=o.lists,
    )
    return text, K.admin_nav(tr, "home")


async def usage(session: AsyncSession, tr: Translator, now: dt.datetime) -> views.Screen:
    o = await admin.overview(session, now)
    rows = [
        f"{tr(f'adm.m.{name}')}: <b>{o.today.get(name, 0)}</b> / {o.week.get(name, 0)}" for name in USAGE_ORDER
    ]
    return tr("adm.usage", head=tr("adm.usage_head"), rows="\n".join(rows)), K.admin_nav(tr, "usage")


async def system(session: AsyncSession, tr: Translator, settings: Settings, now: dt.datetime) -> views.Screen:
    s = await admin.system(session, settings, now)
    db = f"✅ {s.db_ms:.0f} ms" if s.db_ok else "❌"

    def provider(name: str, ready: bool) -> str:
        if name == "none":
            return tr("adm.off")
        return tr("adm.on", name=name) if ready else tr("adm.no_key", name=name)

    if s.worker_age_s is None:
        worker = tr("adm.worker_never")
    elif s.worker_ok:
        worker = tr("adm.worker_ok", age=age(tr, s.worker_age_s))
    else:
        worker = tr("adm.worker_late", age=age(tr, s.worker_age_s))
    d = s.worker_data
    last = tr(
        "adm.last", sent=d.get("reminders_sent", 0), failed=d.get("reminders_failed", 0),
        delay=age(tr, float(d.get("max_delay_s", 0))), digests=d.get("digests_sent", 0),
    ) if d else "—"
    text = tr(
        "adm.system", db=db, ai=provider(s.ai_provider, s.ai_ready), voice=provider(s.voice_provider, s.voice_ready),
        worker=worker, demo=tr("adm.yes") if s.demo_mode else tr("adm.no"), due=s.queue_due,
        oldest=age(tr, s.queue_oldest_s) if s.queue_due else "—", upcoming=s.queue_upcoming_hour,
        paused=s.queue_paused, digests=s.digests_due, last=last,
    )
    return text, K.admin_nav(tr, "system")


async def errors(session: AsyncSession, tr: Translator, now: dt.datetime) -> views.Screen:
    total, groups = await admin.errors(session, now)
    rows = [
        f"• <code>{esc(g.kind)}</code> ×{g.count}\n  {esc(g.source)} · {esc(g.place)} · {age(tr, (now - g.last).total_seconds())}"
        for g in groups
    ]
    return tr("adm.errors", total=total, rows="\n".join(rows) or tr("adm.no_errors")), K.admin_nav(tr, "errors")


async def render(to: str, session: AsyncSession, tr: Translator, settings: Settings) -> views.Screen:
    now = dt.datetime.now(dt.UTC)
    if to == "usage":
        return await usage(session, tr, now)
    if to == "system":
        return await system(session, tr, settings, now)
    if to == "errors":
        return await errors(session, tr, now)
    return await home(session, tr, now)


@router.message(Command("admin"))
async def admin_cmd(message: Message, session: AsyncSession, tr: Translator, settings: Settings) -> None:
    await views.show(message, await render("home", session, tr, settings))


@router.callback_query(AdminCb.filter())
async def admin_nav(
    cq: CallbackQuery, callback_data: AdminCb, session: AsyncSession, tr: Translator, settings: Settings
) -> None:
    await views.show(cq, await render(callback_data.to, session, tr, settings))
