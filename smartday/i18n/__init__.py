"""Tiny dictionary-based localisation (uk / en / ru) plus date formatting helpers."""

from __future__ import annotations

import datetime as dt
import html
from typing import Any

from smartday.i18n import en, ru, uk
from smartday.parsing.recurrence import rule_monthday, rule_parts, rule_time

LOCALES: dict[str, dict[str, Any]] = {"uk": uk.TEXTS, "en": en.TEXTS, "ru": ru.TEXTS}


def t(lang: str, key: str, /, **params: Any) -> str:
    table = LOCALES.get(lang) or LOCALES["en"]
    value = table.get(key)
    if value is None:
        value = LOCALES["en"].get(key, key)
    return value.format(**params) if params else value


class Translator:
    def __init__(self, lang: str) -> None:
        self.lang = lang if lang in LOCALES else "en"

    def __call__(self, key: str, /, **params: Any) -> str:
        return t(self.lang, key, **params)

    def word(self, key: str, index: int) -> str:
        return LOCALES[self.lang][key][index]

    # ---------------------------------------------------------------- dates
    def date(self, d: dt.date, today: dt.date | None = None, weekday: bool = True) -> str:
        if today is not None:
            if d == today:
                return self("day.today")
            if d == today + dt.timedelta(days=1):
                return self("day.tomorrow")
        month = self.word("months_gen", d.month - 1)
        text = f"{month} {d.day}" if self.lang == "en" else f"{d.day} {month}"
        if today is not None and d.year != today.year:
            text += f" {d.year}"
        if weekday:
            text = f"{self.word('wd_short', d.weekday())}, {text}"
        return text

    def when(self, local: dt.datetime, now_local: dt.datetime | None = None, with_time: bool = True) -> str:
        today = now_local.date() if now_local else None
        text = self.date(local.date(), today)
        if with_time:
            text += self("at_time", time=local.strftime("%H:%M"))
        return text

    def rule(self, rule: str) -> str:
        p = rule_parts(rule)
        freq, interval = p["FREQ"], int(p.get("INTERVAL", 1))
        tm = rule_time(rule).strftime("%H:%M")
        days = [("MO", "TU", "WE", "TH", "FR", "SA", "SU").index(d) for d in p.get("BYDAY", "").split(",") if d]
        if freq == "DAILY":
            base = self("rr.daily") if interval == 1 else self("rr.every_n_days", n=interval)
        elif freq == "WEEKLY":
            if days == [0, 1, 2, 3, 4]:
                base = self("rr.weekdays")
            elif days == [5, 6]:
                base = self("rr.weekends")
            else:
                names = ", ".join(self.word("wd_short", d) for d in days)
                base = self("rr.weekly", days=names) if interval == 1 else self("rr.every_n_weeks", n=interval, days=names)
        elif freq == "MONTHLY":
            md = rule_monthday(p)
            day = self("rr.last_day") if md == -1 else self("rr.day_n", n=md)
            base = self("rr.monthly", day=day) if interval == 1 else self("rr.every_n_months", n=interval, day=day)
        else:
            month = int(p.get("BYMONTH", "1"))
            md = rule_monthday(p) or 1
            base = self("rr.yearly", date=self.date(dt.date(2000 if month == 2 and md == 29 else 2001, month, md), weekday=False))
        return base + self("at_time", time=tm)


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def progress_bar(done: int, total: int, width: int = 10) -> str:
    if total <= 0:
        return "▱" * width + " 0%"
    ratio = done / total
    filled = round(ratio * width)
    return "▰" * filled + "▱" * (width - filled) + f" {round(ratio * 100)}%"
