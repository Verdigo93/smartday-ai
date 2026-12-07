"""Recurrence rules (RFC 5545 RRULE) and timezone conversion helpers.

Design:
* Rules are evaluated in the user's *local wall-clock time* (naive datetimes),
  then converted to UTC. "Every day at 10:00" therefore stays at 10:00 local
  time across daylight-saving changes.
* Month days 29-31 are clamped to the last day of shorter months
  (``BYMONTHDAY=28,29,30,31;BYSETPOS=-1`` = "31st, or the last day if shorter").
  The same trick makes "every year on Feb 29" fire on Feb 28 in non-leap years.
* Rule strings are plain iCalendar, so they can be exported to ``.ics`` as-is.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dateutil.rrule import rrule, rrulestr

WEEKDAY_CODES = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_MIN_MONTH_DAYS = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}


# ---------------------------------------------------------------- timezones
def is_valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def to_utc(local_naive: dt.datetime, tz: str) -> dt.datetime:
    """Local wall-clock time -> aware UTC.

    Times in a DST gap (e.g. 03:30 on the spring-forward night) resolve with the
    pre-transition offset, i.e. they fire one hour later on the wall clock.
    Ambiguous times (autumn fall-back) resolve to the first occurrence (fold=0).
    """
    return local_naive.replace(tzinfo=ZoneInfo(tz), fold=0).astimezone(dt.UTC)


def to_local(utc_aware: dt.datetime, tz: str) -> dt.datetime:
    """Aware datetime -> naive local wall-clock time."""
    return utc_aware.astimezone(ZoneInfo(tz)).replace(tzinfo=None)


def local_now(tz: str, now_utc: dt.datetime | None = None) -> dt.datetime:
    return to_local(now_utc or dt.datetime.now(dt.UTC), tz)


# ---------------------------------------------------------------- rule building
def monthday_clause(day: int) -> str:
    """BYMONTHDAY clause with clamping for 29..31; ``-1`` means last day."""
    if day == -1:
        return "BYMONTHDAY=-1"
    if not 1 <= day <= 31:
        raise ValueError("day out of range")
    if day <= 28:
        return f"BYMONTHDAY={day}"
    days = ",".join(str(d) for d in range(28, day + 1))
    return f"BYMONTHDAY={days};BYSETPOS=-1"


@dataclass(frozen=True)
class RuleSpec:
    freq: str  # DAILY | WEEKLY | MONTHLY | YEARLY
    interval: int = 1
    byday: tuple[str, ...] = ()
    monthday: int | None = None  # 1..31 or -1 (last day)
    month: int | None = None


def build_rule(spec: RuleSpec, dtstart: dt.datetime) -> str:
    parts = [f"FREQ={spec.freq}"]
    if spec.interval > 1:
        parts.append(f"INTERVAL={spec.interval}")
    if spec.byday:
        parts.append("BYDAY=" + ",".join(spec.byday))
    if spec.freq == "YEARLY":
        month = spec.month or dtstart.month
        day = spec.monthday or dtstart.day
        parts.append(f"BYMONTH={month}")
        if day > _MIN_MONTH_DAYS[month]:
            parts.append(monthday_clause(day))
        else:
            parts.append(f"BYMONTHDAY={day}")
    elif spec.freq == "MONTHLY":
        parts.append(monthday_clause(spec.monthday or dtstart.day))
    rule = f"DTSTART:{dtstart.replace(second=0, microsecond=0):%Y%m%dT%H%M%S}\nRRULE:" + ";".join(parts)
    _parse(rule)  # validate
    return rule


def _parse(rule: str) -> rrule:
    parsed = rrulestr(rule)
    if not isinstance(parsed, rrule):
        raise ValueError("only single RRULE is supported")
    return parsed


def next_occurrence(rule: str, after_local: dt.datetime) -> dt.datetime | None:
    """First occurrence strictly after ``after_local`` (naive local time)."""
    return _parse(rule).after(after_local.replace(tzinfo=None), inc=False)


def next_run_utc(rule: str, tz: str, after_utc: dt.datetime) -> dt.datetime | None:
    """Next fire time in UTC strictly after ``after_utc``."""
    nxt = next_occurrence(rule, to_local(after_utc, tz))
    while nxt is not None:
        utc = to_utc(nxt, tz)
        if utc > after_utc:  # guards against fall-back repeats
            return utc
        nxt = next_occurrence(rule, nxt)
    return None


def rule_parts(rule: str) -> dict[str, str]:
    line = next(ln for ln in rule.splitlines() if ln.startswith("RRULE:"))
    return dict(p.split("=", 1) for p in line[6:].split(";"))


def rule_time(rule: str) -> dt.time:
    start = next(ln for ln in rule.splitlines() if ln.startswith("DTSTART"))
    return dt.datetime.strptime(start.split(":", 1)[1], "%Y%m%dT%H%M%S").time()


def rule_monthday(parts: dict[str, str]) -> int | None:
    if "BYMONTHDAY" not in parts:
        return None
    days = [int(x) for x in parts["BYMONTHDAY"].split(",")]
    return max(days) if parts.get("BYSETPOS") == "-1" else days[0]
