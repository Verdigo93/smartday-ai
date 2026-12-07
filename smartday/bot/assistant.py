"""Natural-language requests: AI plan -> safe execution, with the offline parser as fallback.

Security model (prompt injection):
* The model never receives stored data, user ids or database ids. It only sees the
  current message (plus the previous one when answering a clarifying question).
* It can only return a ``Plan`` (see ``smartday.ai.schema``), which is validated twice.
* Each intent maps onto the existing services, which are bound to the *current* user
  (``TaskService(session, user)`` etc.). There is no code path that takes a user id
  or a record id from the model.
* Destructive intents (complete/delete) never act directly: the bot looks up the
  user's own items by keywords and shows them as cards with the usual buttons, so
  the user confirms with a tap (deleting also has its own "are you sure?" step).
* No bulk operations exist in the schema at all.
"""

from __future__ import annotations

import datetime as dt
import logging
import re

from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.ai import quota
from smartday.ai.prompt import user_turn
from smartday.ai.providers import AIError, AIProvider
from smartday.ai.schema import Action, Plan
from smartday.bot import keyboards as K
from smartday.bot import smart, views
from smartday.bot.callbacks import QuickCb, RemCb, TaskCb
from smartday.config import Settings
from smartday.db.models import Reminder, Task, User, UserList
from smartday.i18n import Translator, esc
from smartday.parsing.recurrence import RuleSpec, build_rule, local_now, next_occurrence
from smartday.services import metrics
from smartday.services.errors import DomainError
from smartday.services.lists import ListService
from smartday.services.notes import NoteService
from smartday.services.reminders import ReminderService
from smartday.services.tasks import TaskService

log = logging.getLogger(__name__)

MAX_MATCHES = 5
CTX_KEY = "ai_ctx"  # FSM data key: {"text": previous request, "q": our clarifying question, "ts": time}
CTX_TTL_SECONDS = 15 * 60


# ------------------------------------------------------------------ entry point
async def handle_text(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    user: User,
    tr: Translator,
    state: FSMContext,
    provider: AIProvider | None,
    settings: Settings,
    raw: str,
    author: str,
    now: dt.datetime | None = None,
) -> None:
    now = now or dt.datetime.now(dt.UTC)
    data = await state.get_data()
    ctx = data.get(CTX_KEY) if isinstance(data.get(CTX_KEY), dict) else None
    if ctx and now.timestamp() - float(ctx.get("ts", 0)) > CTX_TTL_SECONDS:
        ctx = None

    if provider is None:
        await _offline(message, session, user, tr, state, raw, now)
        return

    if not await quota.try_consume(session, user, settings.ai_daily_limit, now):
        prefix = ""
        if await quota.should_notify(session, user, now):
            prefix = tr("ai.limit", limit=settings.ai_daily_limit) + "\n\n"
        await _offline(message, session, user, tr, state, raw, now, prefix)
        return

    turn = user_turn(
        raw, local_now(user.timezone, now), user.timezone, tr.lang,
        previous_request=ctx.get("text") if ctx else None, question=ctx.get("q") if ctx else None,
    )
    try:
        plan = await provider.plan(turn)
    except AIError as e:
        log.warning("AI unavailable, using offline parser: %s", e)  # reason only, never the text
        await metrics.incr(session, metrics.AI_FALLBACK, now=now)
        await _offline(message, session, user, tr, state, raw, now)
        return

    log.info("AI plan: %s", ",".join(a.intent for a in plan.actions))
    await state.set_data({})
    await execute(message, bot, session, user, tr, state, plan, raw, author, now)


async def _offline(
    message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext,
    raw: str, now: dt.datetime, prefix: str = "",
) -> None:
    out = await smart.from_text(session, user, tr, raw, now=now)
    await out.apply_state(state)
    await message.answer(prefix + out.text, reply_markup=out.markup)


# ------------------------------------------------------------------ execution
async def execute(
    message: Message, bot: Bot, session: AsyncSession, user: User, tr: Translator, state: FSMContext,
    plan: Plan, raw: str, author: str, now: dt.datetime,
) -> None:
    for action in plan.actions:
        try:
            out = await _run(message, bot, session, user, tr, action, raw, author, now)
        except DomainError as e:
            await message.answer(tr(e.key, **e.params))
            continue
        if out is None:  # the action already replied (e.g. list update with notifications)
            continue
        if out.state is not None or out.data:
            await out.apply_state(state)
        await message.answer(out.text, reply_markup=out.markup)


async def _run(
    message: Message, bot: Bot, session: AsyncSession, user: User, tr: Translator,
    a: Action, raw: str, author: str, now: dt.datetime,
) -> smart.Outcome | None:
    match a.intent:
        case "create_task" | "create_reminder":
            return await _create(session, user, tr, a, now)
        case "add_to_list":
            from smartday.bot.handlers.lists import add_to_list

            lst = await _resolve_list(session, user, tr, a.list_name, create=True)
            await add_to_list(message, bot, session, user, tr, lst.id, "\n".join(a.items or []), author)
            return None
        case "create_note":
            await NoteService(session, user).create(a.title or raw)
            return smart.Outcome(tr("notes.saved"), K.created(tr))
        case "show_today":
            return smart.Outcome(*await views.day(session, user, tr, now))
        case "show_tasks":
            return smart.Outcome(*await views.tasks(session, user, tr))
        case "show_reminders":
            return smart.Outcome(*await views.reminders(session, user, tr))
        case "show_list":
            lst = await _resolve_list(session, user, tr, a.list_name, create=False)
            return smart.Outcome(*await views.list_view(session, user, tr, lst))
        case "complete_task" | "delete_task":
            return await _pick_task(session, user, tr, a.query or "")
        case "delete_reminder":
            return await _pick_reminder(session, user, tr, a.query or "")
        case "clarify":
            return smart.Outcome(
                "🤔 " + esc(a.message or ""), K.cancel_only(tr), data={CTX_KEY: {"text": raw[:1500], "q": (a.message or "")[:400], "ts": now.timestamp()}}
            )
        case _:  # "unsupported"
            text = esc(a.message) + "\n\n" if a.message else ""
            return smart.Outcome(text + tr("ai.unsupported"))


# ------------------------------------------------------------------ create
async def _create(session: AsyncSession, user: User, tr: Translator, a: Action, now: dt.datetime) -> smart.Outcome:
    kind = "rem" if a.intent == "create_reminder" else "task"
    title = a.title or ""
    nl = local_now(user.timezone, now)
    clock = a.clock

    if a.repeat is not None and clock is not None:
        r = a.repeat
        if r.freq == "YEARLY":
            assert a.date is not None  # guaranteed by schema validation
            spec = RuleSpec("YEARLY", r.interval, month=a.date.month, monthday=r.monthday or a.date.day)
            start = dt.datetime.combine(nl.date(), clock)
        else:
            byday = tuple(r.weekdays) if r.freq == "WEEKLY" else ()
            if r.freq == "WEEKLY" and not byday:
                byday = (("MO", "TU", "WE", "TH", "FR", "SA", "SU")[(a.date or nl.date()).weekday()],)
            spec = RuleSpec(r.freq, r.interval, byday=byday, monthday=r.monthday if r.freq == "MONTHLY" else None)
            start = dt.datetime.combine(a.date or nl.date(), clock)
        rule = build_rule(spec, start)
        first = next_occurrence(rule, max(nl, start - dt.timedelta(minutes=1)))
        if first is None:
            return smart.Outcome(tr("ai.unsupported"))
        return await smart.finalize(session, user, tr, title, first, rule, True, kind, now)

    if a.date is None and clock is None:
        if kind == "task":
            task = await TaskService(session, user).create(title, now=now)
            return smart.Outcome(
                tr("tasks.created", title=esc(task.title)),
                K.created(tr, [K.btn(tr("btn.open_task"), TaskCb(a="open", id=task.id))]),
            )
        today = nl.date()
        return smart.Outcome(
            tr("rems.pick_date", text=esc(title)),
            K.calendar_kb(tr, today.year, today.month, today),
            data={"cal": {"target": "rem", "text": title}},
        )

    day = a.date
    if day is None:  # time only: today if still ahead, else tomorrow
        assert clock is not None
        day = nl.date() if dt.datetime.combine(nl.date(), clock) > nl else nl.date() + dt.timedelta(days=1)
    when = dt.datetime.combine(day, clock or dt.time())
    return await smart.finalize(session, user, tr, title, when, None, clock is not None, kind, now)


# ------------------------------------------------------------------ lists
_SHOPPING = ("shop", "grocer", "покуп", "продукт", "магазин")
_LIST_WORDS = {"list", "lists", "my", "the", "список", "списку", "списка", "списки", "мій", "мого", "моєму", "мої"}


async def _resolve_list(session: AsyncSession, user: User, tr: Translator, name: str | None, create: bool) -> UserList:
    """The user's list by (fuzzy) name. Unknown names fall back to the default list, or create it."""
    svc = ListService(session, user)
    default = await svc.ensure_default(tr("lists.default"))
    if not name or any(s in name.casefold() for s in _SHOPPING):
        return default
    core = " ".join(w for w in re.findall(r"\w+", name) if w.casefold() not in _LIST_WORDS)
    if not core:
        return default
    lists = await svc.all()
    ids = match(core, [(lst.id, lst.title) for lst in lists])
    if ids:
        return next(lst for lst in lists if lst.id == ids[0])
    if create:  # "add nails to my DIY list" and there is no such list yet
        return await svc.create(core[:1].upper() + core[1:100])
    return default


# ------------------------------------------------------------------ search (user's own items only)
def _stems(text: str) -> list[str]:
    words = re.findall(r"\w+", text.casefold())
    return [w[: max(3, len(w) - 2)] if len(w) > 4 else w for w in words if len(w) >= 3]


def match(query: str, titles: list[tuple[int, str]]) -> list[int]:
    """Rank ``(id, title)`` pairs by how many query word stems they contain."""
    stems = _stems(query)
    q = query.casefold().strip()
    scored: list[tuple[int, int]] = []
    for item_id, title in titles:
        t = title.casefold()
        if stems:
            hits = sum(1 for s in stems if s in t)
            if hits >= max(1, len(stems) - (1 if len(stems) > 2 else 0)):
                scored.append((hits, item_id))
        elif q and q in t:
            scored.append((1, item_id))
    scored.sort(key=lambda x: -x[0])
    return [i for _, i in scored[:MAX_MATCHES]]


async def _pick_task(session: AsyncSession, user: User, tr: Translator, query: str) -> smart.Outcome:
    tasks: list[Task] = await TaskService(session, user).active()
    ids = match(query, [(t.id, t.title) for t in tasks])
    if not ids:
        return smart.Outcome(tr("ai.not_found_task", query=esc(query)))
    by_id = {t.id: t for t in tasks}
    if len(ids) == 1:
        return smart.Outcome(*await views.task_card(session, user, tr, by_id[ids[0]]))
    rows = [[K.btn(K.task_label(by_id[i], None), TaskCb(a="open", id=i))] for i in ids]
    rows.append([K.btn(tr("btn.cancel"), QuickCb(a="cancel"))])
    return smart.Outcome(tr("ai.pick_task", query=esc(query)), K.kb(rows))


async def _pick_reminder(session: AsyncSession, user: User, tr: Translator, query: str) -> smart.Outcome:
    rems: list[Reminder] = await ReminderService(session, user).active()
    ids = match(query, [(r.id, r.text) for r in rems])
    if not ids:
        return smart.Outcome(tr("ai.not_found_rem", query=esc(query)))
    by_id = {r.id: r for r in rems}
    if len(ids) == 1:
        return smart.Outcome(*views.reminder_card(tr, user, by_id[ids[0]]))
    nl = local_now(user.timezone)
    rows = [[K.btn(views.reminder_label(tr, by_id[i], user, nl), RemCb(a="open", id=i))] for i in ids]
    rows.append([K.btn(tr("btn.cancel"), QuickCb(a="cancel"))])
    return smart.Outcome(tr("ai.pick_rem", query=esc(query)), K.kb(rows))
