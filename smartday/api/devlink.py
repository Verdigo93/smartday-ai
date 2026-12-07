"""Local development helper: open the Mini App in a normal browser, signed as a test user.

    python -m smartday.api.devlink --user 111 --seed
    python -m smartday.api.devlink --user 111 --dark --url http://localhost:5173/

Telegram passes the signed user data to a Mini App in the URL hash (``#tgWebAppData=...``);
telegram-web-app.js reads it from there. This script builds the same hash, signed with your
BOT_TOKEN, so the real signature check on the server is exercised: nothing is bypassed.

The printed link is a login for that user for WEBAPP_AUTH_MAX_AGE seconds. Keep it to yourself.
telegram-web-app.js caches the theme per browser tab: open each link in a new tab to switch theme.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from urllib.parse import quote, urlencode

from smartday.api.auth import sign
from smartday.config import get_settings

# Telegram's default themes, so the page looks as it does inside the app
LIGHT = {
    "bg_color": "#ffffff", "secondary_bg_color": "#f0f0f0", "section_bg_color": "#ffffff", "text_color": "#000000",
    "hint_color": "#999999", "link_color": "#2481cc", "button_color": "#2481cc", "button_text_color": "#ffffff",
    "destructive_text_color": "#e53935", "section_header_text_color": "#6d6d72", "section_separator_color": "#e7e7e7",
}
DARK = {
    "bg_color": "#212121", "secondary_bg_color": "#0f0f0f", "section_bg_color": "#212121", "text_color": "#ffffff",
    "hint_color": "#aaaaaa", "link_color": "#8774e1", "button_color": "#8774e1", "button_text_color": "#ffffff",
    "destructive_text_color": "#ff595a", "section_header_text_color": "#aaaaaa", "section_separator_color": "#000000",
}


def build_init_data(user_id: int, bot_token: str, lang: str = "uk", first_name: str = "Tester", auth_date: int | None = None) -> str:
    fields = {
        "auth_date": str(auth_date or int(time.time())),
        "query_id": "AAdevlink",
        "user": json.dumps({"id": user_id, "first_name": first_name, "language_code": lang}, separators=(",", ":"), ensure_ascii=False),
    }
    fields["hash"] = sign(fields, bot_token)
    return urlencode(fields)


def build_link(base_url: str, init_data: str, dark: bool = False) -> str:
    theme = json.dumps(DARK if dark else LIGHT, separators=(",", ":"))
    params = {
        "tgWebAppData": init_data,
        "tgWebAppVersion": "10.1",
        "tgWebAppPlatform": "tdesktop",
        "tgWebAppThemeParams": theme,
    }
    return base_url.split("#")[0] + "#" + "&".join(f"{k}={quote(v, safe='')}" for k, v in params.items())


async def _seed(user_id: int, lang: str) -> None:
    from smartday.db.session import make_engine, make_sessionmaker
    from smartday.services import demo
    from smartday.services.users import get_or_create

    engine = make_engine(get_settings().database_url)
    try:
        async with make_sessionmaker(engine)() as session:
            user, _ = await get_or_create(session, user_id, lang)
            user.onboarded = True
            if not await demo.has_data(session, user):
                await demo.seed(session, user)
            await session.commit()
    finally:
        await engine.dispose()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--user", type=int, default=111, help="Telegram user id to sign in as (use a test id)")
    p.add_argument("--lang", default="uk", choices=["uk", "en", "ru"])
    p.add_argument("--url", default="http://localhost:8080/", help="where the Mini App is served")
    p.add_argument("--dark", action="store_true", help="use Telegram's dark theme colours")
    p.add_argument("--seed", action="store_true", help="fill this user with demo tasks, lists and reminders first")
    args = p.parse_args()

    settings = get_settings()
    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN is not set.")
    if args.seed:
        asyncio.run(_seed(args.user, args.lang))
    print(build_link(args.url, build_init_data(args.user, settings.bot_token, args.lang), args.dark))


if __name__ == "__main__":
    main()
