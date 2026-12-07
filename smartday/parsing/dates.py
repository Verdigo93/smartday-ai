"""Rule-based natural-language date/time parser for Ukrainian, English and Russian.

Works fully offline (no AI). It extracts a date, a time and/or a recurrence
from free text and returns the remaining text as the task/reminder title:

    >>> parse("завтра о 10 подзвонити клієнту", now)
    ParsedWhen(text='подзвонити клієнту', when=<tomorrow 10:00>, ...)

All datetimes here are *naive local* times in the user's timezone.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from dateutil.relativedelta import relativedelta

from smartday.parsing.recurrence import WEEKDAY_CODES, RuleSpec, build_rule, next_occurrence

DEFAULT_HOUR = 9  # used when only a date is known for recurring rules

# ------------------------------------------------------------------ vocab
_WD_UA = (
    r"(?:понеділ(?:ок|ка|ки|кам|ках)|вівтор(?:ок|ка|ки|кам|ках)|серед(?:а|у|и|ам|ах)"
    r"|четвер(?:га|ги|гам|гах)?|п'?ятниц(?:я|ю|і|ям|ях)|субот(?:а|у|и|ам|ах)|неділ(?:я|ю|і|ям|ях))"
)
_WD_EN = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?"
_WD = rf"(?:{_WD_UA}|{_WD_EN})"
_WD_STEMS = (
    ("понеділ", "monday"),
    ("вівтор", "tuesday"),
    ("серед", "wednesday"),
    ("четвер", "thursday"),
    ("пятниц", "friday"),
    ("субот", "saturday"),
    ("неділ", "sunday"),
)

_MONTHS_UA = (
    "січ", "лют", "берез", "квіт", "трав", "черв", "лип", "серп", "верес", "жовт", "листопад", "груд",
)
_MONTH_UA = (
    r"(?:січ(?:ня|ень)|лют(?:ого|ий)|берез(?:ня|ень)|квіт(?:ня|ень)|трав(?:ня|ень)|черв(?:ня|ень)"
    r"|лип(?:ня|ень)|серп(?:ня|ень)|верес(?:ня|ень)|жовт(?:ня|ень)|листопад(?:а)?|груд(?:ня|ень))"
)
_MONTHS_EN = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH_EN = (
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)"
)

_ORD_EN_WORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
    "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "last": -1,
}
_ORD_UA_WORDS = {
    "першого": 1, "другого": 2, "третього": 3, "четвертого": 4, "п'ятого": 5, "пятого": 5,
    "шостого": 6, "сьомого": 7, "восьмого": 8, "дев'ятого": 9, "девятого": 9, "десятого": 10,
    "останнього": -1, "останній": -1,
}
_ORD_EN = r"(?:\d{1,2}(?:st|nd|rd|th)?|" + "|".join(_ORD_EN_WORDS) + ")"
_ORD_UA = r"(?:\d{1,2}(?:-?(?:го|е|ше|ге|тє|те))?|" + "|".join(_ORD_UA_WORDS) + ")"

_POD_HOURS = {  # part of day -> default hour
    "morning": 9, "noon": 12, "afternoon": 14, "evening": 19, "night": 22,
}
_POD_UA = {
    "вранці": "morning", "зранку": "morning", "уранці": "morning", "ранком": "morning",
    "вдень": "afternoon", "удень": "afternoon", "по обіді": "afternoon", "після обіду": "afternoon",
    "опівдні": "noon", "в обід": "noon", "на обід": "noon",
    "ввечері": "evening", "увечері": "evening", "вечором": "evening",
    "вночі": "night", "уночі": "night",
}
_POD_EN = {
    "in the morning": "morning", "morning": "morning",
    "at noon": "noon", "noon": "noon",
    "in the afternoon": "afternoon", "afternoon": "afternoon",
    "in the evening": "evening", "evening": "evening",
    "tonight": "tonight", "at night": "night",
}
_TIME_QUAL = {  # "7 вечора", "10 ранку"
    "ранку": "morning", "зранку": "morning", "вечора": "evening", "дня": "afternoon",
    "ночі": "night", "по обіді": "afternoon",
}


@dataclass
class ParsedWhen:
    text: str
    when: dt.datetime | None = None  # first occurrence, naive local
    rrule: str | None = None
    has_date: bool = False
    has_time: bool = False
    ambiguous_alt: dt.datetime | None = None  # e.g. 17:00 when user typed "о 5"
    ambiguous_alt_rrule: str | None = None
    in_past: bool = False

    @property
    def found(self) -> bool:
        return self.when is not None


@dataclass
class _State:
    low: str
    mask: list[bool] = field(default_factory=list)
    date: dt.date | None = None
    time: dt.time | None = None
    exact: dt.datetime | None = None
    pod: str | None = None
    hour_explicit: bool = False  # am/pm, "вечора", minutes or 24h hour given
    rule: RuleSpec | None = None
    weekday_one_off: int | None = None
    next_week: bool = False

    def cut(self, m: re.Match[str]) -> None:
        a, b = m.span()
        self.low = self.low[:a] + " " * (b - a) + self.low[b:]
        for i in range(a, b):
            self.mask[i] = True


def _norm(text: str) -> str:
    return text.replace("’", "'").replace("ʼ", "'").replace("`", "'").lower()


def _wd_index(token: str) -> int:
    t = token.replace("'", "")
    for i, (ua, en) in enumerate(_WD_STEMS):
        if t.startswith(ua) or t.startswith(en):
            return i
    raise ValueError(token)


def _ordinal(tok: str) -> int:
    tok = tok.strip().replace("'", "'")
    if tok in _ORD_EN_WORDS:
        return _ORD_EN_WORDS[tok]
    if tok in _ORD_UA_WORDS:
        return _ORD_UA_WORDS[tok]
    return int(re.match(r"\d+", tok).group())  # type: ignore[union-attr]


def _month_index(tok: str) -> int:
    for i, stem in enumerate(_MONTHS_UA):
        if tok.startswith(stem):
            return i + 1
    for i, stem in enumerate(_MONTHS_EN):
        if tok.startswith(stem):
            return i + 1
    raise ValueError(tok)


def _search(pattern: str, st: _State) -> re.Match[str] | None:
    return re.search(pattern, st.low)


# ------------------------------------------------------------------ extractors
def _extract_recurrence(st: _State) -> None:
    sep = r"\s*(?:,|\bі\b|\bй\b|\bта\b|\band\b|&)\s*"
    wd_list = rf"{_WD}(?:{sep}{_WD})*"

    # specific weekdays: "кожного понеділка", "щопонеділка", "по понеділках і середах", "every monday"
    for pat in (
        rf"\b(?:(?:кожн(?:ого|ий|ій|у|е)|кожен)\s+|що\s*|по\s+)({wd_list})\b",
        rf"\b(?:every|each)\s+({wd_list})\b",
        rf"\b(?:on\s+)?((?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s"
        rf"(?:{sep}(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s)*)\b",
    ):
        m = _search(pat, st)
        if m:
            days = sorted({_wd_index(t) for t in re.findall(_WD, m.group(1))})
            st.rule = RuleSpec("WEEKLY", byday=tuple(WEEKDAY_CODES[d] for d in days))
            st.cut(m)
            return

    # monthly on a given day
    monthly_day = (
        rf"\b(?:кожного|щомісяця|щомісячно|(?:кожен|кожний)\s+місяць)\s+(?:місяця\s+)?(?P<d>{_ORD_UA})(?:\s+(?:числа|число|дня))?"
        rf"(?:\s+(?:кожного\s+)?місяця)?",
        rf"\b(?P<d>{_ORD_UA})\s+(?:числа|дня)\s+(?:кожного|щомісяця)(?:\s+місяця)?",
        r"\b(?:в|у)?\s*(?P<d>останній)\s+день\s+(?:кожного\s+)?місяця",
        rf"\b(?:(?:on|every|each)\s+)?(?:the\s+)?(?P<d>{_ORD_EN})(?:\s+day)?\s+of\s+(?:every|each)\s+month",
        rf"\b(?:every|each)\s+(?:the\s+)?(?P<d>{_ORD_EN})(?:\s+day)?\s+of\s+(?:the|a)\s+month",
        rf"\b(?:every|each)\s+month\s+on\s+the\s+(?P<d>{_ORD_EN})(?:\s+day)?",
        r"\b(?:every|each)\s+(?P<d>\d{1,2}(?:st|nd|rd|th))\b",
    )
    for pat in monthly_day:
        m = _search(pat, st)
        if m:
            day = _ordinal(m.group("d"))
            if day == -1 or 1 <= day <= 31:
                st.rule = RuleSpec("MONTHLY", monthday=day)
                st.cut(m)
                return

    # interval: "кожні 2 дні", "every 3 weeks"
    m = _search(
        r"\b(?:кожні|every)\s+(?P<n>\d{1,3})\s+(?P<u>дн(?:і|ів)|день|тижн(?:і|ів)|тиждень|місяц(?:і|ів)"
        r"|days?|weeks?|months?)\b",
        st,
    )
    if m:
        n = int(m.group("n"))
        u = m.group("u")
        freq = "DAILY" if u.startswith(("дн", "ден", "day")) else "WEEKLY" if u.startswith(("тиж", "week")) else "MONTHLY"
        if n >= 1:
            st.rule = RuleSpec(freq, interval=n)
            st.cut(m)
            return

    simple = (
        (r"\b(?:по\s+буднях|в\s+будні|щобудня|every\s+weekday|on\s+weekdays|weekdays)\b", RuleSpec("WEEKLY", byday=WEEKDAY_CODES[:5])),
        (r"\b(?:по\s+вихідних|щовихідних|every\s+weekend|on\s+weekends)\b", RuleSpec("WEEKLY", byday=("SA", "SU"))),
        (r"\b(?:щодня|щоденно|кожного\s+дня|кожен\s+день|кожний\s+день|every\s*day|daily)\b", RuleSpec("DAILY")),
        (r"\b(?:щотижня|щотижнево|кожного\s+тижня|(?:кожен|кожний|кожну)\s+(?:тиждень|тижні)|every\s+week|weekly)\b", RuleSpec("WEEKLY")),
        (r"\b(?:щомісяця|щомісячно|кожного\s+місяця|(?:кожен|кожний)\s+місяць|every\s+month|monthly)\b", RuleSpec("MONTHLY")),
        (r"\b(?:щороку|щорічно|кожного\s+року|кожен\s+рік|every\s+year|yearly|annually)\b", RuleSpec("YEARLY")),
    )
    for pat, spec in simple:
        m = _search(pat, st)
        if m:
            st.rule = spec
            st.cut(m)
            return


def _extract_relative(st: _State, now: dt.datetime) -> None:
    pats = (
        (r"\bчерез\s+пів\s*години\b|\bчерез\s+півгодини\b|\bin\s+half\s+an\s+hour\b", 30, "min"),
        (r"\bчерез\s+півтори\s+години\b|\bin\s+an\s+hour\s+and\s+a\s+half\b", 90, "min"),
    )
    for pat, n, _unit in pats:
        m = _search(pat, st)
        if m:
            st.exact = now + dt.timedelta(minutes=n)
            st.cut(m)
            return
    m = _search(
        r"\b(?:через|in)\s+(?:(?P<n>\d{1,4})\s*|(?P<one>an?|one)\s+)?"
        r"(?P<u>хв(?:илин[уи]?)?|хвилин|годин[уи]?|год|дн(?:і|ів|я)|день|тижн(?:і|ів|я)|тиждень"
        r"|місяц(?:ь|і|ів|я)|minutes?|mins?|hours?|hrs?|h|days?|weeks?|months?)(?=\W|$)",
        st,
    )
    if not m:
        return
    if m.group("n") is None and m.group("one") is None and not m.group("u").startswith(("хв", "год", "дн", "ден", "тиж", "міс")):
        return
    n = int(m.group("n")) if m.group("n") else 1
    u = m.group("u")
    if u.startswith(("хв", "min")):
        st.exact = now + dt.timedelta(minutes=n)
    elif u.startswith(("год", "h")):
        st.exact = now + dt.timedelta(hours=n)
    elif u.startswith(("дн", "ден", "day")):
        st.date = now.date() + dt.timedelta(days=n)
    elif u.startswith(("тиж", "week")):
        st.date = now.date() + dt.timedelta(weeks=n)
    else:
        st.date = now.date() + relativedelta(months=n)
    st.cut(m)


def _valid_date(y: int, mth: int, d: int) -> dt.date | None:
    try:
        return dt.date(y, mth, d)
    except ValueError:
        return None


def _future_date(now: dt.datetime, mth: int, d: int, year: int | None) -> dt.date | None:
    if year is not None:
        if year < 100:
            year += 2000
        return _valid_date(year, mth, d)
    cand = _valid_date(now.year, mth, d)
    if cand is not None and cand < now.date():
        cand = _valid_date(now.year + 1, mth, d)
    if cand is None:  # Feb 29 in a non-leap year -> next leap year
        for y in range(now.year, now.year + 8):
            cand = _valid_date(y, mth, d)
            if cand and cand >= now.date():
                break
    return cand


def _extract_time_prefixed(st: _State) -> None:
    """Strong time markers handled before dates: '10am', 'о 10', 'at 10:30'."""
    m = _search(r"(?:\bat\s+)?\b(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ap>a\.?m\.?|p\.?m\.?)(?=\W|$)", st)
    if m:
        h, mi = int(m.group("h")), int(m.group("m") or 0)
        if 1 <= h <= 12 and mi < 60:
            pm = m.group("ap").startswith("p")
            h = (h % 12) + (12 if pm else 0)
            st.time, st.hour_explicit = dt.time(h, mi), True
            st.cut(m)
            return
    quals = "|".join(_TIME_QUAL)
    m = _search(
        rf"\b(?:о|об)\s+(?P<h>\d{{1,2}})(?:[:.](?P<m>\d{{2}}))?(?:\s*год(?:ин[іиу]?)?\.?)?(?:\s+(?P<q>{quals}))?(?=\W|$)",
        st,
    ) or _search(
        rf"\b(?:в|у)\s+(?P<h>\d{{1,2}})(?:(?::(?P<m>\d{{2}}))(?:\s*год(?:ин[іиу]?)?\.?)?(?:\s+(?P<q>{quals}))?"
        rf"|\s*год(?:ин[іиу]?)?\.?(?:\s+(?P<q2>{quals}))?|\s+(?P<q3>{quals}))(?=\W|$)",
        st,
    ) or _search(r"\bat\s+(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?(?:\s*o'?clock)?(?=\W|$)", st)
    if not m:
        m = _search(r"\bна\s+(?P<h>\d{1,2}):(?P<m>\d{2})\b", st)
    if m:
        _apply_time_match(st, m)


def _apply_time_match(st: _State, m: re.Match[str]) -> bool:
    h, mi = int(m.group("h")), int(m.group("m") or 0)
    if h > 23 or mi > 59:
        return False
    gd = m.groupdict()
    q = gd.get("q") or gd.get("q2") or gd.get("q3")
    if q:
        h = _apply_qual(h, _TIME_QUAL[q])
        st.hour_explicit = True
    elif m.group("m") is not None or h >= 13 or h == 0 or h >= 8:
        st.hour_explicit = True
    st.time = dt.time(h, mi)
    st.cut(m)
    return True


def _apply_qual(h: int, pod: str) -> int:
    if pod in ("evening", "night", "tonight"):
        if pod == "night" and h <= 4:
            return h
        return h + 12 if h < 12 else h
    if pod == "afternoon":
        return h + 12 if h < 12 else h
    if pod == "morning" and h == 12:
        return 0
    return h


def _extract_date(st: _State, now: dt.datetime) -> None:
    m = _search(r"\b(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})\b", st)
    if m:
        d = _valid_date(int(m.group("y")), int(m.group("m")), int(m.group("d")))
        if d:
            st.date = d
            st.cut(m)
            return
    m = _search(r"\b(?P<d>\d{1,2})[./](?P<m>\d{1,2})(?:[./](?P<y>\d{4}|\d{2}))?\b(?![:.]\d)", st)
    if m:
        y = int(m.group("y")) if m.group("y") else None
        d = _future_date(now, int(m.group("m")), int(m.group("d")), y) if 1 <= int(m.group("m")) <= 12 else None
        if d:
            st.date = d
            st.cut(m)
            return
    for pat in (
        rf"\b(?P<d>\d{{1,2}})(?:-?(?:го|е))?\s+(?P<mon>{_MONTH_UA})(?:\s+(?P<y>\d{{4}})(?:\s*(?:р\.|року))?)?",
        rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<mon>{_MONTH_EN})\b(?:,?\s+(?P<y>\d{{4}}))?",
        rf"\b(?P<mon>{_MONTH_EN})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<y>\d{{4}}))?",
    ):
        m = _search(pat, st)
        if m:
            y = int(m.group("y")) if m.group("y") else None
            d = _future_date(now, _month_index(m.group("mon")), int(m.group("d")), y)
            if d:
                st.date = d
                st.cut(m)
                return
    words = (
        (r"\b(?:післязавтра|позавтра|the\s+day\s+after\s+tomorrow|day\s+after\s+tomorrow)\b", 2),
        (r"\b(?:завтра|tomorrow)\b", 1),
        (r"\b(?:сьогодні|today)\b", 0),
    )
    for pat, add in words:
        m = _search(pat, st)
        if m:
            st.date = now.date() + dt.timedelta(days=add)
            st.cut(m)
            return
    m = _search(r"\b(?:наступного\s+тижня|на\s+наступному\s+тижні|next\s+week)\b", st)
    if m:
        st.date = now.date() + dt.timedelta(days=7 - now.weekday())
        st.cut(m)
        return
    m = _search(r"\b(?:на\s+вихідних|this\s+weekend|on\s+the\s+weekend)\b", st)
    if m:
        st.date = now.date() + dt.timedelta(days=(5 - now.weekday()) % 7)
        st.cut(m)
        return
    m = _search(rf"\b(?:(?:у|в|во|on|this|next|наступн(?:ого|ий|у|ої))\s+)?(?P<wd>{_WD})\b", st)
    if m:
        st.weekday_one_off = _wd_index(m.group("wd"))
        st.next_week = bool(re.match(r"(?:next|наступн)", m.group(0).strip()))
        st.cut(m)


def _extract_time_loose(st: _State) -> None:
    if st.time is None:
        m = _search(r"(?<![\d.:/])\b(?P<h>\d{1,2}):(?P<m>\d{2})\b", st)
        if m:
            _apply_time_match(st, m)
    if st.time is None:
        quals = "|".join(q for q in _TIME_QUAL if q != "дня")
        m = _search(rf"\b(?P<h>\d{{1,2}})\s+(?P<q>{quals})\b", st)
        if m:
            _apply_time_match(st, m)
    # part of day words
    for table in (_POD_UA, _POD_EN):
        for word in sorted(table, key=len, reverse=True):
            m = _search(rf"\b{re.escape(word)}\b", st)
            if m:
                st.pod = table[word]
                st.cut(m)
                return


_LEAD = re.compile(
    r"^(?:(?:будь\s+ласка|пожалуйста|please)[,\s]+)?"
    r"(?:нагадай(?:те)?(?:\s+мені)?|нагадування|напомни(?:те)?(?:\s+мне)?|напоминание|remind\s+me|reminder)?"
    r"[\s,:-]*(?:що\s+треба|що\s+потрібно|про\s+те,?\s+що|щоб|що|про|что\s+нужно|что\s+надо|чтобы|что|о|об"
    r"|to|that|about)?\s+",
    re.IGNORECASE,
)
_EDGE_WORDS = {"о", "об", "в", "во", "у", "на", "at", "on", "the", "of", "і", "и", "та", "and", "по", "for", "-", "—", ","}


def _clean_text(original: str, mask: list[bool]) -> str:
    kept = "".join(" " if mask[i] else ch for i, ch in enumerate(original))
    kept = re.sub(r"\s+", " ", kept).strip()
    kept = _LEAD.sub("", kept + " ", count=1).strip() if _LEAD.match(kept + " ") else kept
    words = kept.split(" ")
    while words and words[0].lower().strip(",.:;") in _EDGE_WORDS | {""}:
        words.pop(0)
    while words and words[-1].lower().strip(",.:;!?") in _EDGE_WORDS | {""}:
        words.pop()
    kept = " ".join(words)
    kept = re.sub(r"\s+([,.!?;:])", r"\1", kept).strip(" ,;:-—")
    kept = kept.rstrip(".")
    return kept[:1].upper() + kept[1:] if kept else kept


# ------------------------------------------------------------------ Russian
# Russian date words are mapped to their Ukrainian equivalents before parsing, so every
# rule above works for Russian too. The title keeps the user's original words: the cut
# mask is mapped back from the translated string to the original one (see ``parse``).
_RU_WORDS: dict[str, str] = {
    # relative days and units
    "сегодня": "сьогодні", "послезавтра": "післязавтра",
    "минут": "хвилин", "минуты": "хвилини", "минуту": "хвилину", "мин": "хв",
    "час": "годину", "часа": "години", "часов": "годин", "полчаса": "півгодини", "полтора": "півтори",
    "дней": "днів",
    "неделю": "тиждень", "недели": "тижні", "недель": "тижнів", "неделе": "тижні",
    "месяц": "місяць", "месяца": "місяця", "месяцев": "місяців", "месяце": "місяці",
    # parts of day and time qualifiers
    "утром": "вранці", "днем": "вдень", "вечером": "ввечері", "ночью": "вночі", "полдень": "опівдні",
    "утра": "ранку", "вечера": "вечора", "ночи": "ночі",
    # weekdays
    "понедельник": "понеділок", "понедельника": "понеділка", "понедельникам": "понеділках",
    "вторник": "вівторок", "вторника": "вівторка", "вторникам": "вівторках",
    "среда": "середа", "среду": "середу", "среды": "середи", "средам": "середах",
    "четвергам": "четвергах",
    "пятница": "п'ятниця", "пятницу": "п'ятницю", "пятницы": "п'ятниці", "пятницам": "п'ятницях",
    "суббота": "субота", "субботу": "суботу", "субботы": "суботи", "субботам": "суботах",
    "воскресенье": "неділя", "воскресенья": "неділі", "воскресеньям": "неділях",
    # recurrence
    "каждый": "кожний", "каждую": "кожну", "каждое": "кожне", "каждого": "кожного", "каждой": "кожного",
    "каждые": "кожні", "ежедневно": "щодня", "еженедельно": "щотижня", "ежемесячно": "щомісяця",
    "ежегодно": "щороку", "будням": "буднях", "будни": "будні", "выходным": "вихідних",
    "выходных": "вихідних", "выходные": "вихідні", "и": "і",
    "следующей": "наступному", "следующую": "наступну", "следующий": "наступний", "следующего": "наступного",
    "последний": "останній", "последнего": "останнього",
    "первого": "першого", "второго": "другого", "третьего": "третього", "шестого": "шостого", "седьмого": "сьомого",
    # months (genitive)
    "января": "січня", "февраля": "лютого", "марта": "березня", "апреля": "квітня", "мая": "травня",
    "июня": "червня", "июля": "липня", "августа": "серпня", "сентября": "вересня", "октября": "жовтня",
    "ноября": "листопада", "декабря": "грудня",
    # reminder wording
    "напомни": "нагадай", "напомните": "нагадайте", "мне": "мені", "напоминание": "нагадування",
    "чтобы": "щоб", "что": "що",
}
_WORD = re.compile(r"[^\W\d_]+")
_RU_DATE_CUE = re.compile(
    r"завтра|сегодня|понедельн|вторн|сред[аыу]|четверг|пятниц|суббот|воскресен|ежедн|еженед|ежемес|кажд|будн|выходн"
    r"|числа|январ|феврал|марта|апрел|мая|июн|июл|август|сентябр|октябр|ноябр|декабр|недел|\d[./]\d"
)


def _translate_ru(text: str) -> tuple[str, list[tuple[int, int, int, int, bool]]]:
    """Return the translated text and segments (orig_a, orig_b, new_a, new_b, translated)."""
    out: list[str] = []
    segs: list[tuple[int, int, int, int, bool]] = []
    pos = new = 0
    # Russian says "в 10" for "at 10". Only applied to text without Ukrainian letters and with a date cue
    # ("завтра в 10", "в пятницу в 18"), so "купить молоко в 2 магазинах" is not read as 02:00.
    russian_at = not re.search(r"[іїєґ]", text, re.IGNORECASE) and bool(_RU_DATE_CUE.search(text.lower()))
    for m in _WORD.finditer(text):
        word = m.group(0).lower().replace("ё", "е")
        repl = _RU_WORDS.get(word)
        if (
            repl is None and russian_at and word in ("в", "во") and re.match(r"\s+\d", text[m.end():])
            # "в 2 магазинах", "в 3 комнатах": a count of places (prepositional plural), not a time
            and not re.match(r"\s+\d+\s+[а-яё]+[ая]х(?![а-яё])", text[m.end():], re.IGNORECASE)
        ):
            repl = "о"
        if repl is None:
            continue
        a, b = m.span()
        if a > pos:
            out.append(text[pos:a])
            segs.append((pos, a, new, new + a - pos, False))
            new += a - pos
        out.append(repl)
        segs.append((a, b, new, new + len(repl), True))
        new += len(repl)
        pos = b
    if pos < len(text):
        out.append(text[pos:])
        segs.append((pos, len(text), new, new + len(text) - pos, False))
    return "".join(out), segs


def _map_mask(mask: list[bool], segs: list[tuple[int, int, int, int, bool]], size: int) -> list[bool]:
    orig = [False] * size
    for a, b, na, nb, translated in segs:
        if translated:
            cut = any(mask[na:nb])
            for i in range(a, b):
                orig[i] = cut
        else:
            orig[a:b] = mask[na:nb]
    return orig


# ------------------------------------------------------------------ main entry
def parse(text: str, now: dt.datetime) -> ParsedWhen:
    """Parse ``text`` relative to ``now`` (naive local time of the user)."""
    now = now.replace(second=0, microsecond=0, tzinfo=None)
    original = text
    text, segs = _translate_ru(text)
    st = _State(low=_norm(text), mask=[False] * len(text))
    if len(st.low) != len(text):  # extremely rare unicode case-folding change
        st.low = text.lower()[: len(text)].ljust(len(text))

    _extract_recurrence(st)
    _extract_relative(st, now)
    _extract_time_prefixed(st)
    _extract_date(st, now)
    _extract_time_loose(st)

    result = ParsedWhen(text=_clean_text(original, _map_mask(st.mask, segs, len(original))))

    if st.exact is not None:
        result.when, result.has_date, result.has_time = st.exact, True, True
        return result

    # resolve time of day
    tm = st.time
    if st.pod == "tonight":
        st.date = st.date or now.date()
        tm = tm or dt.time(20, 0)
        if st.time and st.time.hour < 12:
            tm = dt.time(st.time.hour + 12, st.time.minute)
    elif st.pod is not None:
        if tm is not None:
            tm = dt.time(_apply_qual(tm.hour, st.pod), tm.minute)
            st.hour_explicit = True
        else:
            tm = dt.time(_POD_HOURS[st.pod], 0)
            st.hour_explicit = True
    result.has_time = tm is not None

    if st.rule is not None:
        result.has_date = True
        start_time = tm or dt.time(DEFAULT_HOUR, 0)
        base = st.date or now.date()
        if st.weekday_one_off is not None and st.rule.freq != "WEEKLY":
            base = now.date() + dt.timedelta(days=(st.weekday_one_off - now.weekday()) % 7)
        spec = st.rule
        if spec.freq == "WEEKLY" and not spec.byday:
            wd = st.weekday_one_off if st.weekday_one_off is not None else base.weekday()
            spec = RuleSpec("WEEKLY", interval=spec.interval, byday=(WEEKDAY_CODES[wd],))
        if spec.freq == "YEARLY" and st.date is not None and spec.monthday is None:
            # "every year on Feb 29": keep month/day, but start counting from today
            spec = RuleSpec("YEARLY", interval=spec.interval, monthday=st.date.day, month=st.date.month)
            base = now.date()
        if spec.freq in ("MONTHLY", "YEARLY") and spec.monthday is None:
            spec = RuleSpec(
                spec.freq, interval=spec.interval, monthday=base.day,
                month=base.month if spec.freq == "YEARLY" else None,
            )
        result.rrule, result.when = _first(spec, base, start_time, now)
        _set_ambiguity(result, st, tm)
        if result.ambiguous_alt is not None:
            alt_time = dt.time(start_time.hour + 12, start_time.minute)
            result.ambiguous_alt_rrule, result.ambiguous_alt = _first(spec, base, alt_time, now)
        return result

    if st.weekday_one_off is not None and st.date is None:
        delta = (st.weekday_one_off - now.weekday()) % 7
        if st.next_week and delta == 0:
            delta = 7
        st.date = now.date() + dt.timedelta(days=delta)
        if delta == 0 and (tm is None or dt.datetime.combine(st.date, tm) <= now):
            st.date += dt.timedelta(days=7)

    if st.date is None and tm is None:
        return result

    result.has_date = st.date is not None
    if st.date is None:
        assert tm is not None
        when = dt.datetime.combine(now.date(), tm)
        if when <= now:
            when += dt.timedelta(days=1)
    else:
        when = dt.datetime.combine(st.date, tm or dt.time(DEFAULT_HOUR, 0))
    result.when = when
    result.in_past = result.has_time and when <= now
    _set_ambiguity(result, st, tm)
    return result


def _first(spec: RuleSpec, base: dt.date, start: dt.time, now: dt.datetime) -> tuple[str | None, dt.datetime | None]:
    if spec.interval > 1:
        # "every 2 weeks": the series starts at the nearest matching day, not at
        # the (possibly past) base date, otherwise the first run could be skipped.
        single = RuleSpec(spec.freq, byday=spec.byday, monthday=spec.monthday, month=spec.month)
        first_single = next_occurrence(build_rule(single, dt.datetime.combine(base, start)), now)
        if first_single is None:
            return None, None
        rule = build_rule(spec, first_single)
        return rule, first_single
    rule = build_rule(spec, dt.datetime.combine(base, start))
    first = next_occurrence(rule, now)
    return (rule, first) if first is not None else (None, None)


def _set_ambiguity(result: ParsedWhen, st: _State, tm: dt.time | None) -> None:
    """'о 5' could mean 05:00 or 17:00 - let the bot ask."""
    if tm is not None and not st.hour_explicit and 1 <= tm.hour <= 7 and result.when is not None:
        result.ambiguous_alt = result.when + dt.timedelta(hours=12)
