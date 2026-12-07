"""Recurrence edge cases: month ends, leap years, DST, missed runs."""

from __future__ import annotations

import datetime as dt

from smartday.parsing.recurrence import RuleSpec, build_rule, next_occurrence, next_run_utc, to_local, to_utc

UTC = dt.UTC


def occurrences(rule: str, start: dt.datetime, n: int) -> list[dt.datetime]:
    out, cur = [], start
    for _ in range(n):
        cur = next_occurrence(rule, cur)
        assert cur is not None
        out.append(cur)
    return out


def test_monthly_31st_falls_back_to_last_day() -> None:
    rule = build_rule(RuleSpec("MONTHLY", monthday=31), dt.datetime(2026, 1, 31, 10))
    got = [d.date() for d in occurrences(rule, dt.datetime(2026, 1, 1), 5)]
    assert got == [dt.date(2026, 1, 31), dt.date(2026, 2, 28), dt.date(2026, 3, 31), dt.date(2026, 4, 30), dt.date(2026, 5, 31)]


def test_monthly_30th_in_leap_february() -> None:
    rule = build_rule(RuleSpec("MONTHLY", monthday=30), dt.datetime(2028, 1, 30, 10))
    got = [d.date() for d in occurrences(rule, dt.datetime(2028, 1, 31), 2)]
    assert got == [dt.date(2028, 2, 29), dt.date(2028, 3, 30)]


def test_last_day_of_month() -> None:
    rule = build_rule(RuleSpec("MONTHLY", monthday=-1), dt.datetime(2026, 1, 1, 9))
    got = [d.date() for d in occurrences(rule, dt.datetime(2026, 1, 1), 3)]
    assert got == [dt.date(2026, 1, 31), dt.date(2026, 2, 28), dt.date(2026, 3, 31)]


def test_yearly_feb_29() -> None:
    rule = build_rule(RuleSpec("YEARLY", monthday=29, month=2), dt.datetime(2026, 1, 1, 9))
    got = [d.date() for d in occurrences(rule, dt.datetime(2026, 1, 1), 3)]
    assert got == [dt.date(2026, 2, 28), dt.date(2027, 2, 28), dt.date(2028, 2, 29)]


def test_daily_keeps_local_time_across_dst_kyiv() -> None:
    tz = "Europe/Kyiv"
    rule = build_rule(RuleSpec("DAILY"), dt.datetime(2026, 3, 27, 10))
    # Kyiv switches to summer time on 2026-03-29 (UTC+2 -> UTC+3)
    t1 = next_run_utc(rule, tz, dt.datetime(2026, 3, 28, 9, tzinfo=UTC))
    t2 = next_run_utc(rule, tz, t1)  # type: ignore[arg-type]
    assert t1 == dt.datetime(2026, 3, 29, 7, tzinfo=UTC)  # 10:00 EEST
    assert to_local(t1, tz).hour == 10  # type: ignore[arg-type]
    assert to_local(t2, tz).hour == 10  # type: ignore[arg-type]


def test_dst_autumn_fall_back_fires_once() -> None:
    tz = "Europe/Kyiv"
    # 03:30 happens twice on 2026-10-25 in Kyiv
    rule = build_rule(RuleSpec("DAILY"), dt.datetime(2026, 10, 20, 3, 30))
    first = next_run_utc(rule, tz, dt.datetime(2026, 10, 24, 23, 0, tzinfo=UTC))
    second = next_run_utc(rule, tz, first)  # type: ignore[arg-type]
    assert first is not None and second is not None
    assert to_local(first, tz).date() == dt.date(2026, 10, 25)
    assert to_local(second, tz).date() == dt.date(2026, 10, 26)


def test_dst_spring_gap_time_still_fires() -> None:
    tz = "Europe/Kyiv"
    rule = build_rule(RuleSpec("DAILY"), dt.datetime(2026, 3, 20, 3, 30))  # 03:30 does not exist on 03-29
    t = next_run_utc(rule, tz, dt.datetime(2026, 3, 28, 23, 0, tzinfo=UTC))
    assert t is not None
    assert to_local(t, tz).date() == dt.date(2026, 3, 29)
    assert to_local(t, tz).hour == 4  # shifted forward by the gap


def test_new_york_weekly() -> None:
    tz = "America/New_York"
    rule = build_rule(RuleSpec("WEEKLY", byday=("MO",)), dt.datetime(2026, 11, 2, 9))
    t = next_run_utc(rule, tz, to_utc(dt.datetime(2026, 11, 3, 0, 0), tz))
    assert t is not None
    assert to_local(t, tz) == dt.datetime(2026, 11, 9, 9)


def test_missed_runs_are_skipped_after_downtime() -> None:
    from smartday.db.models import Reminder
    from smartday.services.reminders import compute_next

    tz = "Europe/Kyiv"
    rule = build_rule(RuleSpec("DAILY"), dt.datetime(2026, 1, 1, 9))
    rem = Reminder(text="x", rrule=rule, next_run_at=to_utc(dt.datetime(2026, 1, 2, 9), tz))
    now = to_utc(dt.datetime(2026, 1, 10, 12), tz)  # bot was down for a week
    nxt = compute_next(rem, tz, now)
    assert nxt is not None and to_local(nxt, tz) == dt.datetime(2026, 1, 11, 9)
