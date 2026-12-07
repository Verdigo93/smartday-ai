"""FastAPI application: the backend of the Telegram Mini App.

Every request must carry ``Authorization: tma <initData>``. The user is the one
in the validated initData, so all queries are scoped to that user through the
same services and repositories the bot uses (same limits, same validation).
One database session per request: committed on success, rolled back on error.
"""

import datetime as dt
import logging
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

from dateutil.rrule import rrulestr
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.api import auth
from smartday.api import schemas as S
from smartday.config import Settings, get_settings
from smartday.db.models import Reminder, Task, User
from smartday.i18n import t
from smartday.parsing.recurrence import local_now, to_local, to_utc
from smartday.repositories import ReminderRepository, TaskRepository
from smartday.services import metrics, stats
from smartday.services import users as user_service
from smartday.services.errors import DomainError, Forbidden, LimitExceeded, NotFound
from smartday.services.lists import ListService
from smartday.services.tasks import TaskService

log = logging.getLogger(__name__)
WEBAPP_DIST = Path(__file__).resolve().parents[2] / "webapp" / "dist"
MAX_OCCURRENCES = 62  # per recurring reminder per calendar month


class Ctx:
    """Per-request context: the authenticated user and their DB session."""

    def __init__(self, session: AsyncSession, user: User, now: dt.datetime) -> None:
        self.session, self.user, self.now = session, user, now
        self.local_now = local_now(user.timezone, now)

    def local(self, value: dt.datetime) -> dt.datetime:
        return to_local(value, self.user.timezone)

    def day_bounds(self, day: dt.date, days: int = 1) -> tuple[dt.datetime, dt.datetime]:
        a = to_utc(dt.datetime.combine(day, dt.time()), self.user.timezone)
        b = to_utc(dt.datetime.combine(day + dt.timedelta(days=days), dt.time()), self.user.timezone)
        return a, b


class RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self.hits: dict[int, deque[float]] = defaultdict(deque)

    def allow(self, user_id: int) -> bool:
        now = time.monotonic()
        q = self.hits[user_id]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            return False
        q.append(now)
        return True


def create_app(settings: Settings | None = None, sessionmaker: async_sessionmaker[AsyncSession] | None = None) -> FastAPI:
    settings = settings or get_settings()
    if sessionmaker is None:
        from smartday.db.session import make_engine, make_sessionmaker

        sessionmaker = make_sessionmaker(make_engine(settings.database_url))
    app = FastAPI(title="SmartDay AI Mini App API", docs_url=None, redoc_url=None, openapi_url=None)
    limiter = RateLimiter(settings.api_rate_limit_per_minute)

    # ------------------------------------------------------------ errors
    def _lang(request: Request) -> str:
        return getattr(request.state, "lang", "en")

    @app.exception_handler(DomainError)
    async def _domain(request: Request, e: DomainError) -> JSONResponse:
        code = 404 if isinstance(e, NotFound) else 403 if isinstance(e, Forbidden) else 409 if isinstance(e, LimitExceeded) else 422
        return JSONResponse({"error": e.key, "message": t(_lang(request), e.key, **e.params)}, status_code=code)

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, _e: RequestValidationError) -> JSONResponse:
        # field details are not echoed back: they could contain the user's text
        return JSONResponse({"error": "err.invalid", "message": t(_lang(request), "err.invalid")}, status_code=422)

    @app.middleware("http")
    async def _headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # ------------------------------------------------------------ auth + session
    async def ctx(request: Request) -> AsyncIterator[Ctx]:
        header = request.headers.get("authorization", "")
        if not header.startswith("tma "):
            raise HTTPException(401, "auth required")
        try:
            tg = auth.validate(header[4:], settings.bot_token, settings.webapp_auth_max_age)
        except auth.InitDataError as e:
            log.info("rejected initData: %s", e)  # reason only, never the data
            raise HTTPException(401, "invalid auth") from None
        if not limiter.allow(tg.id):
            raise HTTPException(429, "too many requests")
        async with sessionmaker() as session:
            try:
                user, _ = await user_service.get_or_create(session, tg.id, tg.language_code)
                now = dt.datetime.now(dt.UTC)
                user_service.touch(user, now)
                request.state.lang = user.language
                request.state.first_name = tg.first_name
                yield Ctx(session, user, now)
                await session.commit()
            except BaseException:
                await session.rollback()
                raise

    C = Annotated[Ctx, Depends(ctx)]

    # ------------------------------------------------------------ serialisers
    def task_out(c: Ctx, task: Task, reminded: set[int] | None = None) -> S.TaskOut:
        date = time_ = None
        overdue = False
        if task.due_at is not None:
            local = c.local(task.due_at)
            date = local.date().isoformat()
            time_ = None if task.all_day else f"{local:%H:%M}"
            overdue = not task.done and local.date() < c.local_now.date()
        return S.TaskOut(
            id=task.id, title=task.title, category=task.category, priority=task.priority, done=task.done,
            date=date, time=time_, overdue=overdue, has_reminder=bool(reminded and task.id in reminded),
        )

    async def reminded_ids(c: Ctx) -> set[int]:
        rems = await ReminderRepository(c.session, c.user.id).list(Reminder.status == "active", Reminder.task_id.is_not(None))
        return {r.task_id for r in rems if r.task_id is not None}

    def rem_out(c: Ctx, rem: Reminder, at_local: dt.datetime | None = None) -> S.ReminderOut:
        local = at_local or c.local(rem.next_run_at)
        return S.ReminderOut(id=rem.id, text=rem.text, date=local.date().isoformat(), time=f"{local:%H:%M}", repeats=bool(rem.rrule))

    def occurrences(c: Ctx, rem: Reminder, start: dt.datetime, end: dt.datetime) -> list[dt.datetime]:
        """Local fire times of an active reminder within [start, end)."""
        first = c.local(rem.next_run_at)
        if rem.rrule is None:
            return [first] if start <= first < end else []
        out: list[dt.datetime] = []
        rule = rrulestr(rem.rrule)
        for occ in rule.xafter(max(start, first), count=MAX_OCCURRENCES, inc=True):  # type: ignore[union-attr]
            if occ >= end:
                break
            out.append(occ)
        return out

    def week_out(st: stats.WeekStats, can_back: bool) -> S.Week:
        return S.Week(
            start=st.start.isoformat(), end=st.end.isoformat(), created=st.created, completed=st.completed,
            planned=st.planned, planned_done=st.planned_done, per_day=st.per_day, top_categories=st.top_categories,
            notes=st.notes, prev_completed=st.prev_completed, overdue_now=st.overdue_now, streak=st.streak,
            can_go_back=can_back,
        )

    def due_local(date: dt.date | None, time_: dt.time | None) -> tuple[dt.datetime | None, bool]:
        if date is None:
            return None, False
        return dt.datetime.combine(date, time_ or dt.time()), time_ is None

    # ------------------------------------------------------------ routes
    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/me", response_model=S.Me)
    async def me(c: C, request: Request) -> S.Me:
        return S.Me(
            id=c.user.id, first_name=request.state.first_name, language=c.user.language, timezone=c.user.timezone,
            now=f"{c.local_now:%Y-%m-%dT%H:%M}", demo_mode=settings.demo_mode,
        )

    @app.get("/api/dashboard", response_model=S.Dashboard)
    async def dashboard(c: C) -> S.Dashboard:
        today = c.local_now.date()
        a, b = c.day_bounds(today)
        repo = TaskRepository(c.session, c.user.id)
        rem_ids = await reminded_ids(c)
        today_tasks = await repo.list(Task.due_at >= a, Task.due_at < b, order_by=[Task.done, Task.due_at, Task.id])
        overdue = await repo.list(Task.done.is_(False), Task.due_at < a, order_by=[Task.due_at])
        done_today = await repo.count(Task.done.is_(True), Task.done_at >= a, Task.done_at < b)
        rems = await ReminderRepository(c.session, c.user.id).list(Reminder.status == "active", Reminder.task_id.is_(None))
        upcoming = sorted(
            (occ, r) for r in rems for occ in occurrences(c, r, c.local_now, c.local_now + dt.timedelta(days=1))
        )[:5]
        wstart = stats.week_start(today)
        st = await stats.week_stats(c.session, c.user, wstart, c.now)
        return S.Dashboard(
            today=[task_out(c, x, rem_ids) for x in today_tasks],
            overdue=[task_out(c, x, rem_ids) for x in overdue],
            reminders=[rem_out(c, r, occ) for occ, r in upcoming],
            done_today=done_today,
            week=week_out(st, True),
        )

    @app.get("/api/tasks", response_model=list[S.TaskOut])
    async def tasks(c: C, filter: Annotated[str, Query(pattern="^(active|today|done)$")] = "active") -> list[S.TaskOut]:  # noqa: A002
        svc = TaskService(c.session, c.user)
        if filter == "done":
            items = await svc.completed(limit=100)
        elif filter == "today":
            a, b = c.day_bounds(c.local_now.date())
            items = await svc.for_day(a, b)
        else:
            items = await svc.active(limit=300)
        rem_ids = await reminded_ids(c)
        return [task_out(c, x, rem_ids) for x in items]

    @app.post("/api/tasks", response_model=S.TaskOut, status_code=201)
    async def create_task(c: C, body: S.TaskIn) -> S.TaskOut:
        when, all_day = due_local(body.date, body.time)
        task = await TaskService(c.session, c.user).create(
            body.title, category=body.category, priority=body.priority, due_local=when,
            remind=body.remind and not all_day, all_day=all_day, now=c.now,
        )
        return task_out(c, task, await reminded_ids(c))

    @app.patch("/api/tasks/{task_id}", response_model=S.TaskOut)
    async def patch_task(c: C, task_id: int, body: S.TaskPatch) -> S.TaskOut:
        svc = TaskService(c.session, c.user)
        if body.title is not None or body.category is not None or body.priority is not None:
            await svc.update(task_id, title=body.title, category=body.category, priority=body.priority)
        if body.set_due:
            when, all_day = due_local(body.date, body.time)
            await svc.set_due(task_id, when, body.remind and not all_day, all_day=all_day, now=c.now)
        task = await svc.get(task_id)
        if body.done is not None and body.done != task.done:
            task = await svc.set_done(task_id, body.done, now=c.now)
        return task_out(c, task, await reminded_ids(c))

    @app.delete("/api/tasks/{task_id}", status_code=204)
    async def delete_task(c: C, task_id: int) -> None:
        await TaskService(c.session, c.user).delete(task_id)

    @app.get("/api/calendar", response_model=S.Calendar)
    async def calendar(c: C, month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]) -> S.Calendar:
        y, m = map(int, month.split("-"))
        if not 2000 <= y <= 2100:
            raise HTTPException(422, "month out of range")
        first = dt.date(y, m, 1)
        nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
        a, b = c.day_bounds(first, (nxt - first).days)
        days: dict[str, S.DayCount] = {}
        for task in await TaskRepository(c.session, c.user.id).list(Task.due_at >= a, Task.due_at < b):
            assert task.due_at is not None
            d = days.setdefault(c.local(task.due_at).date().isoformat(), S.DayCount())
            d.tasks += 1
            d.done += task.done
        start, end = dt.datetime.combine(first, dt.time()), dt.datetime.combine(nxt, dt.time())
        for rem in await ReminderRepository(c.session, c.user.id).list(Reminder.status == "active", Reminder.task_id.is_(None)):
            for occ in occurrences(c, rem, start, end):
                days.setdefault(occ.date().isoformat(), S.DayCount()).reminders += 1
        return S.Calendar(month=month, days=dict(sorted(days.items())))

    @app.get("/api/day", response_model=S.Day)
    async def day(c: C, date: dt.date) -> S.Day:
        a, b = c.day_bounds(date)
        rem_ids = await reminded_ids(c)
        items = await TaskRepository(c.session, c.user.id).list(Task.due_at >= a, Task.due_at < b, order_by=[Task.done, Task.due_at, Task.id])
        start = dt.datetime.combine(date, dt.time())
        rems = await ReminderRepository(c.session, c.user.id).list(Reminder.status == "active", Reminder.task_id.is_(None))
        found = sorted((occ, r) for r in rems for occ in occurrences(c, r, start, start + dt.timedelta(days=1)))
        return S.Day(date=date.isoformat(), tasks=[task_out(c, x, rem_ids) for x in items],
                     reminders=[rem_out(c, r, occ) for occ, r in found])

    @app.get("/api/stats", response_model=S.Week)
    async def week(c: C, offset: Annotated[int, Query(ge=-12, le=0)] = 0) -> S.Week:
        start = stats.week_start(c.local_now.date(), offset)
        st = await stats.week_stats(c.session, c.user, start, c.now)
        joined = stats.week_start(c.local(c.user.created_at).date())
        if offset == 0:
            await metrics.incr(c.session, metrics.STATS_VIEWED, now=c.now)
        return week_out(st, start > joined and offset > -12)

    # ------------------------------------------------------------ lists
    async def list_detail(svc: ListService, list_id: int) -> S.ListDetail:
        lst = await svc.get(list_id)
        items = await svc.items(list_id)
        return S.ListDetail(id=lst.id, title=lst.title, owned=lst.owner_id == svc.user.id,
                            items=[S.ItemOut(id=i.id, text=i.text, checked=i.checked) for i in items])

    @app.get("/api/lists", response_model=list[S.ListOut])
    async def lists(c: C) -> list[S.ListOut]:
        svc = ListService(c.session, c.user)
        out = []
        for lst in await svc.all():
            items = await svc.items(lst.id)
            out.append(S.ListOut(id=lst.id, title=lst.title, owned=lst.owner_id == c.user.id,
                                 items=len(items), checked=sum(i.checked for i in items)))
        return out

    @app.post("/api/lists", response_model=S.ListDetail, status_code=201)
    async def create_list(c: C, body: S.TitleIn) -> S.ListDetail:
        svc = ListService(c.session, c.user)
        lst = await svc.create(body.title)
        return await list_detail(svc, lst.id)

    @app.get("/api/lists/{list_id}", response_model=S.ListDetail)
    async def get_list(c: C, list_id: int) -> S.ListDetail:
        return await list_detail(ListService(c.session, c.user), list_id)

    @app.post("/api/lists/{list_id}/items", response_model=S.ListDetail)
    async def add_items(c: C, list_id: int, body: S.ItemsIn) -> S.ListDetail:
        svc = ListService(c.session, c.user)
        await svc.add_items(list_id, body.text)
        return await list_detail(svc, list_id)

    @app.post("/api/lists/{list_id}/clear", response_model=S.ListDetail)
    async def clear_list(c: C, list_id: int) -> S.ListDetail:
        svc = ListService(c.session, c.user)
        await svc.clear_checked(list_id)
        return await list_detail(svc, list_id)

    @app.post("/api/items/{item_id}/toggle", response_model=S.ItemOut)
    async def toggle_item(c: C, item_id: int) -> S.ItemOut:
        item = await ListService(c.session, c.user).toggle(item_id)
        return S.ItemOut(id=item.id, text=item.text, checked=item.checked)

    @app.delete("/api/items/{item_id}", status_code=204)
    async def delete_item(c: C, item_id: int) -> None:
        await ListService(c.session, c.user).delete_item(item_id)

    # ------------------------------------------------------------ the Mini App itself
    if WEBAPP_DIST.is_dir():
        app.mount("/", StaticFiles(directory=WEBAPP_DIST, html=True), name="webapp")
    else:
        log.warning("webapp/dist not found: the API runs without the Mini App frontend (run `npm run build` in webapp/)")
    return app
