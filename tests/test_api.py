"""Stage 4: Mini App API — initData signature, data isolation, tasks, calendar, stats, lists."""

from __future__ import annotations

import datetime as dt
import json
import time
from collections.abc import AsyncIterator
from urllib.parse import urlencode

import httpx2
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.api import auth
from smartday.api.app import create_app
from smartday.config import Settings
from smartday.db.models import ListItem, ListMember, Reminder, Task, User
from smartday.parsing.recurrence import RuleSpec, build_rule, local_now, next_run_utc, to_utc
from tests.conftest import create_user

TOKEN = "123456:TEST-token-for-tests"


def init_data(uid: int, *, token: str = TOKEN, auth_date: int | None = None, lang: str = "uk", **extra: str) -> str:
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps({"id": uid, "first_name": "Anna", "language_code": lang}, separators=(",", ":")),
        **extra,
    }
    fields["hash"] = auth.sign(fields, token)
    return urlencode(fields)


def H(uid: int, **kw: object) -> dict[str, str]:  # noqa: N802
    return {"Authorization": "tma " + init_data(uid, **kw)}  # type: ignore[arg-type]


@pytest_asyncio.fixture
async def client(sessionmaker: async_sessionmaker[AsyncSession], settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    app = create_app(settings.model_copy(update={"api_rate_limit_per_minute": 1000}), sessionmaker)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as c:
        yield c


# ====================================================================== signature
def test_validate_accepts_genuine_and_rejects_tampering() -> None:
    good = init_data(7)
    assert auth.validate(good, TOKEN, 3600).id == 7

    forged_user = good.replace("%22id%22%3A7", "%22id%22%3A8")
    assert forged_user != good
    bad_cases = {
        "other user id": forged_user,
        "other bot token": init_data(7, token="999:other"),
        "expired": init_data(7, auth_date=int(time.time()) - 7200),
        "from the future": init_data(7, auth_date=int(time.time()) + 3600),
        "no hash": good.rsplit("&hash=", 1)[0],
        "garbage": "%%%not-a-query",
        "empty": "",
        "duplicate keys": good + "&auth_date=1",
    }
    for name, data in bad_cases.items():
        with pytest.raises(auth.InitDataError):
            auth.validate(data, TOKEN, 3600)
            pytest.fail(name)


def test_validate_includes_unknown_fields_in_signature() -> None:
    # Newer Telegram clients add fields (e.g. "signature"): they are part of the checked string.
    data = init_data(7, signature="abc", chat_instance="-1")
    assert auth.validate(data, TOKEN, 3600).id == 7
    with pytest.raises(auth.InitDataError):
        auth.validate(data.replace("signature=abc", "signature=abd"), TOKEN, 3600)


async def test_requests_without_valid_auth_are_refused(client: httpx2.AsyncClient) -> None:
    assert (await client.get("/api/health")).status_code == 200
    assert (await client.get("/api/me")).status_code == 401
    assert (await client.get("/api/me", headers={"Authorization": "Bearer x"})).status_code == 401
    assert (await client.get("/api/me", headers=H(1, token="1:wrong"))).status_code == 401
    r = await client.get("/api/me", headers=H(1))
    assert r.status_code == 200 and r.json()["first_name"] == "Anna" and r.headers["cache-control"] == "no-store"


async def test_first_visit_creates_the_user(client: httpx2.AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    r = await client.get("/api/me", headers=H(555, lang="ru"))
    assert r.json()["language"] == "ru"
    async with sessionmaker() as s:
        assert await s.get(User, 555) is not None


async def test_rate_limit(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    app = create_app(settings.model_copy(update={"api_rate_limit_per_minute": 3}), sessionmaker)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://t") as c:
        codes = [(await c.get("/api/me", headers=H(1))).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


# ====================================================================== tasks
async def test_task_lifecycle(client: httpx2.AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    today = (await client.get("/api/me", headers=H(1))).json()["now"][:10]
    r = await client.post("/api/tasks", headers=H(1), json={
        "title": "  Звіт   для клієнта ", "category": "work", "priority": 3, "date": today, "time": "23:59", "remind": True,
    })
    assert r.status_code == 201
    task = r.json()
    assert task | {"id": 0} == {"id": 0, "title": "Звіт для клієнта", "category": "work", "priority": 3, "done": False,
                                "date": today, "time": "23:59", "overdue": False, "has_reminder": True}
    tid = task["id"]

    r = await client.post("/api/tasks", headers=H(1), json={"title": "Без дати"})
    assert r.json()["date"] is None

    assert [t["title"] for t in (await client.get("/api/tasks?filter=today", headers=H(1))).json()] == ["Звіт для клієнта"]
    assert len((await client.get("/api/tasks", headers=H(1))).json()) == 2

    r = await client.patch(f"/api/tasks/{tid}", headers=H(1), json={"title": "Звіт v2", "category": "home"})
    assert r.json()["title"] == "Звіт v2" and r.json()["category"] == "home"
    r = await client.patch(f"/api/tasks/{tid}", headers=H(1), json={"set_due": True, "date": today})
    assert r.json()["time"] is None and r.json()["has_reminder"] is False  # all-day: reminder removed
    r = await client.patch(f"/api/tasks/{tid}", headers=H(1), json={"done": True})
    assert r.json()["done"] is True
    assert [t["id"] for t in (await client.get("/api/tasks?filter=done", headers=H(1))).json()] == [tid]

    assert (await client.delete(f"/api/tasks/{tid}", headers=H(1))).status_code == 204
    assert (await client.patch(f"/api/tasks/{tid}", headers=H(1), json={"done": False})).status_code == 404


async def test_task_validation_errors_are_clean(client: httpx2.AsyncClient) -> None:
    for body in ({"title": ""}, {"title": "x", "category": "hacking"}, {"title": "x", "priority": 9},
                 {"title": "x", "time": "10:00"}, {"title": "x" * 501}):
        r = await client.post("/api/tasks", headers=H(1), json=body)
        assert r.status_code == 422 and r.json()["error"] == "err.invalid"
        assert "x" * 50 not in r.text  # the user's input is not echoed
    assert (await client.get("/api/tasks?filter=everything", headers=H(1))).status_code == 422


async def test_limit_exceeded_is_409(sessionmaker, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    from smartday import config

    config.get_settings.cache_clear()
    import os

    os.environ["MAX_TASKS_PER_USER"] = "1"
    try:
        app = create_app(settings, sessionmaker)
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://t") as c:
            assert (await c.post("/api/tasks", headers=H(1), json={"title": "a"})).status_code == 201
            r = await c.post("/api/tasks", headers=H(1), json={"title": "b"})
        assert r.status_code == 409 and r.json()["error"] == "err.limit" and r.json()["message"]
    finally:
        del os.environ["MAX_TASKS_PER_USER"]
        config.get_settings.cache_clear()


# ====================================================================== isolation
async def test_users_cannot_touch_each_others_data(client: httpx2.AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    tid = (await client.post("/api/tasks", headers=H(1), json={"title": "secret of user 1"})).json()["id"]
    lid = (await client.post("/api/lists", headers=H(1), json={"title": "Private list"})).json()["id"]
    item = (await client.post(f"/api/lists/{lid}/items", headers=H(1), json={"text": "Milk"})).json()["items"][0]["id"]

    assert (await client.get("/api/tasks", headers=H(2))).json() == []
    assert (await client.get("/api/lists", headers=H(2))).json() == []
    for method, url, body in [
        ("PATCH", f"/api/tasks/{tid}", {"done": True}),
        ("PATCH", f"/api/tasks/{tid}", {"title": "pwned"}),
        ("DELETE", f"/api/tasks/{tid}", None),
        ("GET", f"/api/lists/{lid}", None),
        ("POST", f"/api/lists/{lid}/items", {"text": "spam"}),
        ("POST", f"/api/lists/{lid}/clear", None),
        ("POST", f"/api/items/{item}/toggle", None),
        ("DELETE", f"/api/items/{item}", None),
    ]:
        r = await client.request(method, url, headers=H(2), json=body)
        assert r.status_code == 404, (method, url, r.status_code)
    async with sessionmaker() as s:
        task = await s.get(Task, tid)
        assert task is not None and task.title == "secret of user 1" and not task.done
        assert (await s.execute(select(ListItem))).scalar_one().checked is False


async def test_shared_list_member_can_edit_but_not_owner_actions(client: httpx2.AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    lid = (await client.post("/api/lists", headers=H(1), json={"title": "Family"})).json()["id"]
    await client.get("/api/me", headers=H(2))
    async with sessionmaker() as s, s.begin():
        s.add(ListMember(list_id=lid, user_id=2))
    r = await client.post(f"/api/lists/{lid}/items", headers=H(2), json={"text": "хліб, молоко і яйця"})
    assert [i["text"] for i in r.json()["items"]] == ["Хліб", "Молоко", "Яйця"] and r.json()["owned"] is False
    lists_1 = (await client.get("/api/lists", headers=H(1))).json()
    assert lists_1 == [{"id": lid, "title": "Family", "owned": True, "items": 3, "checked": 0}]
    first = r.json()["items"][0]["id"]
    assert (await client.post(f"/api/items/{first}/toggle", headers=H(1))).json()["checked"] is True
    r = await client.post(f"/api/lists/{lid}/clear", headers=H(2))
    assert len(r.json()["items"]) == 2


# ====================================================================== calendar, day, dashboard, stats
async def _seed(sm: async_sessionmaker[AsyncSession]) -> dt.date:
    async with sm() as s, s.begin():
        user = await create_user(s, 1)
        user.created_at = dt.datetime.now(dt.UTC) - dt.timedelta(days=30)
        today = local_now(user.timezone).date()
        tz = user.timezone

        def at(d: dt.date, h: int) -> dt.datetime:
            return to_utc(dt.datetime.combine(d, dt.time(h)), tz)

        s.add_all([
            Task(user_id=1, title="Today late", due_at=at(today, 23), category="work"),
            Task(user_id=1, title="Done today", due_at=at(today, 0), done=True, done_at=dt.datetime.now(dt.UTC)),
            Task(user_id=1, title="Overdue", due_at=at(today - dt.timedelta(days=3), 9)),
            Task(user_id=1, title="Next week", due_at=at(today + dt.timedelta(days=7), 9)),
        ])
        weekly = build_rule(RuleSpec("WEEKLY", byday=("MO", "TH")), dt.datetime.combine(today, dt.time(23, 30)))
        s.add(Reminder(user_id=1, text="Gym", rrule=weekly, next_run_at=next_run_utc(weekly, tz, dt.datetime.now(dt.UTC))))
        s.add(Reminder(user_id=1, text="One-off", next_run_at=at(today + dt.timedelta(days=1), 10)))
    return today


async def test_calendar_day_dashboard_and_stats(client: httpx2.AsyncClient, sessionmaker) -> None:  # type: ignore[no-untyped-def]
    today = await _seed(sessionmaker)
    month = f"{today:%Y-%m}"
    cal = (await client.get(f"/api/calendar?month={month}", headers=H(1))).json()
    assert cal["days"][today.isoformat()]["tasks"] == 2 and cal["days"][today.isoformat()]["done"] == 1
    gym_days = [d for d, v in cal["days"].items() if v["reminders"]]
    for d in gym_days:
        wd = dt.date.fromisoformat(d).weekday()
        assert wd in (0, 3) or d == (today + dt.timedelta(days=1)).isoformat()
    for bad in ("2026-13", "26-01", "abcd-ef", "1999-01"):
        assert (await client.get(f"/api/calendar?month={bad}", headers=H(1))).status_code == 422

    day = (await client.get(f"/api/day?date={today.isoformat()}", headers=H(1))).json()
    assert [t["title"] for t in day["tasks"]] == ["Today late", "Done today"]
    tomorrow = (await client.get(f"/api/day?date={today + dt.timedelta(days=1)}", headers=H(1))).json()
    assert "One-off" in [r["text"] for r in tomorrow["reminders"]]

    dash = (await client.get("/api/dashboard", headers=H(1))).json()
    assert [t["title"] for t in dash["overdue"]] == ["Overdue"] and dash["overdue"][0]["overdue"] is True
    assert {t["title"] for t in dash["today"]} == {"Today late", "Done today"}
    assert dash["done_today"] == 1 and dash["week"]["completed"] >= 1 and len(dash["week"]["per_day"]) == 7

    w = (await client.get("/api/stats", headers=H(1))).json()
    assert w["can_go_back"] is True and w["overdue_now"] == 1
    assert (await client.get("/api/stats?offset=1", headers=H(1))).status_code == 422
    assert (await client.get("/api/stats?offset=-13", headers=H(1))).status_code == 422


async def test_lists_create_and_limit_title(client: httpx2.AsyncClient) -> None:
    r = await client.post("/api/lists", headers=H(1), json={"title": "x" * 101})
    assert r.status_code == 422
    r = await client.post("/api/lists", headers=H(1), json={"title": "Дача"})
    assert r.status_code == 201 and r.json()["items"] == [] and r.json()["owned"] is True
    lid = r.json()["id"]
    r = await client.post(f"/api/lists/{lid}/items", headers=H(1), json={"text": "a, b"})
    item = r.json()["items"][0]["id"]
    assert (await client.delete(f"/api/items/{item}", headers=H(1))).status_code == 204
    assert len((await client.get(f"/api/lists/{lid}", headers=H(1))).json()["items"]) == 1


# ------------------------------------------------------------------ bot side of the Mini App
async def test_app_command_without_url(harness) -> None:  # type: ignore[no-untyped-def]
    await harness.send(1, "/app")
    assert "WEBAPP_URL" in harness.fake.last_text()


async def test_app_command_opens_webapp(sessionmaker, settings) -> None:  # type: ignore[no-untyped-def]
    from smartday.bot import app as bot_app
    from tests.conftest import BotHarness, detach_routers
    from tests.fake_telegram import make_bot

    detach_routers()
    s = settings.model_copy(update={"webapp_url": "https://smartday.example.com/"})
    bot, fake = make_bot()
    h = BotHarness(bot_app.build_dispatcher(sessionmaker, s), bot, fake)
    await h.send(1, "/app", lang="en")
    button = fake.last_markup().inline_keyboard[0][0]
    assert button.text == "📱 App"
    assert button.web_app.url == "https://smartday.example.com/"


async def test_menu_button_and_commands() -> None:
    from aiogram.methods import SetChatMenuButton, SetMyCommands

    from smartday.bot import app as bot_app
    from tests.fake_telegram import make_bot

    bot, fake = make_bot()
    await bot_app.set_commands(bot, webapp=True)
    await bot_app.set_menu_button(bot, "https://smartday.example.com/")
    await bot_app.set_menu_button(bot, "")
    cmds = [c for c in fake.calls if isinstance(c, SetMyCommands)]
    assert all(c.commands[0].command == "app" for c in cmds)
    menus = [c for c in fake.calls if isinstance(c, SetChatMenuButton)]
    assert menus[0].menu_button.web_app.url == "https://smartday.example.com/"
    assert menus[1].menu_button.type == "commands"


def test_webapp_url_must_be_https() -> None:
    from pydantic import ValidationError

    from smartday.config import Settings

    with pytest.raises(ValidationError):
        Settings(bot_token="1:x", webapp_url="http://insecure.example.com")
    assert Settings(bot_token="1:x", webapp_url=" https://ok.example.com ").webapp_url == "https://ok.example.com"


def test_devlink_produces_a_valid_signed_link() -> None:
    from urllib.parse import parse_qs, urlsplit

    from smartday.api import auth, devlink

    token = "123456:TEST-token-for-tests"
    link = devlink.build_link("http://localhost:8080/", devlink.build_init_data(777, token, "en"), dark=True)
    params = parse_qs(urlsplit(link).fragment)
    user = auth.validate(params["tgWebAppData"][0], token, max_age=60)
    assert (user.id, user.language_code) == (777, "en")
    assert '"bg_color":"#212121"' in params["tgWebAppThemeParams"][0]
    with pytest.raises(auth.InitDataError):
        auth.validate(params["tgWebAppData"][0], "999:other-bot", max_age=60)
