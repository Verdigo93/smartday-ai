"""User profile and settings."""

from __future__ import annotations

import datetime as dt
import re

from sqlalchemy.ext.asyncio import AsyncSession

from smartday.config import get_settings
from smartday.db.models import User
from smartday.parsing.recurrence import is_valid_timezone
from smartday.services import digests
from smartday.services.errors import InvalidInput

LANGUAGES = ("uk", "en", "ru")


def pick_language(telegram_code: str | None) -> str:
    code = (telegram_code or "").lower()
    if code.startswith("uk"):
        return "uk"
    if code.startswith(("ru", "be", "kk")):
        return "ru"
    if code:
        return "en"
    return get_settings().default_language


ACTIVITY_RESOLUTION = dt.timedelta(minutes=5)


def touch(user: User, now: dt.datetime) -> None:
    """Record activity. Rewriting the row on every message is a needless write: 5-minute precision is plenty
    for "active today" statistics and the 14-day digest pause."""
    last = user.last_active_at
    if last is None or now - last >= ACTIVITY_RESOLUTION:
        user.last_active_at = now


async def get_or_create(session: AsyncSession, user_id: int, telegram_lang: str | None) -> tuple[User, bool]:
    user = await session.get(User, user_id)
    if user is not None:
        return user, False
    user = User(
        id=user_id,
        language=pick_language(telegram_lang),
        timezone=get_settings().default_timezone,
        onboarded=False,
    )
    session.add(user)
    await session.flush()
    return user, True


def set_language(user: User, lang: str) -> None:
    if lang not in LANGUAGES:
        raise InvalidInput()
    user.language = lang


def parse_timezone(raw: str) -> str:
    """Accept an IANA name ('Europe/Kyiv') or a UTC offset ('+3', 'UTC-5', 'GMT+5:30')."""
    raw = raw.strip()
    if "/" in raw and is_valid_timezone(raw):
        return raw
    for cand in (raw, raw.title(), raw.replace(" ", "_").title()):
        if is_valid_timezone(cand) and "/" in cand:
            return cand
    m = re.fullmatch(r"(?:utc|gmt)?\s*([+-])\s*(\d{1,2})(?::?(00|30|45))?", raw.lower())
    if m:
        sign, hours, minutes = m.group(1), int(m.group(2)), m.group(3)
        if hours <= 14 and (minutes in (None, "00")):
            if hours == 0:
                return "UTC"
            # POSIX Etc/ zones have inverted signs: UTC+3 == Etc/GMT-3
            return f"Etc/GMT{'-' if sign == '+' else '+'}{hours}"
    if raw.upper() in ("UTC", "GMT"):
        return "UTC"
    raise InvalidInput("err.timezone")


def set_timezone(user: User, tz: str) -> None:
    if not is_valid_timezone(tz):
        raise InvalidInput("err.timezone")
    user.timezone = tz
    digests.reschedule(user)  # digest times are local wall-clock times


def set_quiet_hours(user: User, start: dt.time | None, end: dt.time | None) -> None:
    if (start is None) != (end is None) or (start is not None and start == end):
        raise InvalidInput()
    user.quiet_start, user.quiet_end = start, end


def in_quiet_hours(user: User, local: dt.datetime) -> bool:
    if user.quiet_start is None or user.quiet_end is None:
        return False
    t = local.time()
    s, e = user.quiet_start, user.quiet_end
    return (s <= t < e) if s < e else (t >= s or t < e)


def quiet_end_after(user: User, local: dt.datetime) -> dt.datetime:
    """The local moment when the current quiet period ends."""
    assert user.quiet_end is not None
    end = dt.datetime.combine(local.date(), user.quiet_end)
    return end if end > local else end + dt.timedelta(days=1)
