"""Offline date parser (Ukrainian + English)."""

from __future__ import annotations

import datetime as dt

import pytest

from smartday.parsing.dates import parse
from smartday.parsing.recurrence import rule_parts

NOW = dt.datetime(2026, 12, 7, 11, 20)  # Monday


def D(*a: int) -> dt.datetime:  # noqa: N802
    return dt.datetime(*a)


@pytest.mark.parametrize(
    ("text", "title", "when"),
    [
        ("Remind me tomorrow at 10 AM to call my client.", "Call my client", D(2026, 12, 8, 10)),
        ("завтра о 10 подзвонити клієнту", "Подзвонити клієнту", D(2026, 12, 8, 10)),
        ("Нагадай у п'ятницю ввечері забрати посилку.", "Забрати посилку", D(2026, 12, 11, 19)),
        ("Нагадай у пʼятницю ввечері забрати посилку", "Забрати посилку", D(2026, 12, 11, 19)),
        ("через 2 години випити ліки", "Випити ліки", D(2026, 12, 7, 13, 20)),
        ("через годину перевірити пошту", "Перевірити пошту", D(2026, 12, 7, 12, 20)),
        ("через пів години дзвінок", "Дзвінок", D(2026, 12, 7, 11, 50)),
        ("in 15 minutes check the oven", "Check the oven", D(2026, 12, 7, 11, 35)),
        ("in an hour stretch", "Stretch", D(2026, 12, 7, 12, 20)),
        ("in 3 days at 9:30 dentist", "Dentist", D(2026, 12, 10, 9, 30)),
        ("25.12 о 19 вечеря", "Вечеря", D(2026, 12, 25, 19)),
        ("25.12.2027 о 19:00 вечеря", "Вечеря", D(2027, 12, 25, 19)),
        ("2027-01-15 14:00 звіт", "Звіт", D(2027, 1, 15, 14)),
        ("December 25 at 6pm party", "Party", D(2026, 12, 25, 18)),
        ("on 3rd of january at 8am flight", "Flight", D(2027, 1, 3, 8)),
        ("17:45 забрати дітей", "Забрати дітей", D(2026, 12, 7, 17, 45)),
        ("10:00 зустріч", "Зустріч", D(2026, 12, 8, 10)),  # already passed today -> tomorrow
        ("о 7 вечора вечеря", "Вечеря", D(2026, 12, 7, 19)),
        ("tonight at 9 movie", "Movie", D(2026, 12, 7, 21)),
        ("післязавтра о 12:15 обід з Олею", "Обід з Олею", D(2026, 12, 9, 12, 15)),
        ("next friday report", "Report", D(2026, 12, 11, 9)),
        ("в понеділок о 9 планірка", "Планірка", D(2026, 12, 14, 9)),
        ("у понеділок о 15 планірка", "Планірка", D(2026, 12, 7, 15)),
        ("завтра вранці пробіжка", "Пробіжка", D(2026, 12, 8, 9)),
        ("tomorrow afternoon call bank", "Call bank", D(2026, 12, 8, 14)),
    ],
)
def test_one_off(text: str, title: str, when: dt.datetime) -> None:
    r = parse(text, NOW)
    assert r.text == title
    assert r.when == when
    assert r.rrule is None


@pytest.mark.parametrize(
    ("text", "title", "freq", "extra", "first"),
    [
        ("Remind me to pay the electricity bill on the first day of every month.", "Pay the electricity bill", "MONTHLY", {"BYMONTHDAY": "1"}, D(2027, 1, 1, 9)),
        ("кожного 1-го числа оплатити інтернет", "Оплатити інтернет", "MONTHLY", {"BYMONTHDAY": "1"}, D(2027, 1, 1, 9)),
        ("every 1st of the month at 10:00 rent", "Rent", "MONTHLY", {"BYMONTHDAY": "1"}, D(2027, 1, 1, 10)),
        ("every 15th pay rent", "Pay rent", "MONTHLY", {"BYMONTHDAY": "15"}, D(2026, 12, 15, 9)),
        ("кожного понеділка о 9:00 планірка", "Планірка", "WEEKLY", {"BYDAY": "MO"}, D(2026, 12, 14, 9)),
        ("щопонеділка о 18 спорт", "Спорт", "WEEKLY", {"BYDAY": "MO"}, D(2026, 12, 7, 18)),
        ("по понеділках і середах о 18:30 спортзал", "Спортзал", "WEEKLY", {"BYDAY": "MO,WE"}, D(2026, 12, 7, 18, 30)),
        ("every monday and thursday at 7pm gym", "Gym", "WEEKLY", {"BYDAY": "MO,TH"}, D(2026, 12, 7, 19)),
        ("щодня о 8 зарядка", "Зарядка", "DAILY", {}, D(2026, 12, 8, 8)),
        ("every day at 22:00 read", "Read", "DAILY", {}, D(2026, 12, 7, 22)),
        ("по буднях о 9 пошта", "Пошта", "WEEKLY", {"BYDAY": "MO,TU,WE,TH,FR"}, D(2026, 12, 8, 9)),
        ("щотижня о 10 прибирання", "Прибирання", "WEEKLY", {"BYDAY": "MO"}, D(2026, 12, 14, 10)),
        ("кожні 2 тижні полити кактус", "Полити кактус", "WEEKLY", {"INTERVAL": "2"}, D(2026, 12, 14, 9)),
        ("в останній день місяця закрити звіт", "Закрити звіт", "MONTHLY", {"BYMONTHDAY": "-1"}, D(2026, 12, 31, 9)),
        ("щороку 29 лютого день народження", "День народження", "YEARLY", {"BYMONTH": "2"}, D(2027, 2, 28, 9)),
    ],
)
def test_recurring(text: str, title: str, freq: str, extra: dict[str, str], first: dt.datetime) -> None:
    r = parse(text, NOW)
    assert r.text == title
    assert r.rrule is not None
    parts = rule_parts(r.rrule)
    assert parts["FREQ"] == freq
    for k, v in extra.items():
        assert parts[k] == v
    assert r.when == first


def test_monthly_31st_is_clamped() -> None:
    r = parse("31 числа щомісяця звіт", NOW)
    assert r.rrule is not None and "BYSETPOS=-1" in r.rrule
    assert r.when == D(2026, 12, 31, 9)


def test_no_date_returns_plain_text() -> None:
    r = parse("купити молоко", NOW)
    assert not r.found
    assert r.text == "Купити молоко"


def test_numbers_in_text_are_not_times() -> None:
    r = parse("у 3 магазинах купити хліб", NOW)
    assert not r.found


def test_ambiguous_hour_offers_alternative() -> None:
    r = parse("о 5 зустріч", NOW)
    assert r.when == D(2026, 12, 8, 5)
    assert r.ambiguous_alt == D(2026, 12, 8, 17)


def test_explicit_qualifier_is_not_ambiguous() -> None:
    assert parse("о 5 вечора зустріч", NOW).ambiguous_alt is None
    assert parse("at 5pm meeting", NOW).ambiguous_alt is None
    assert parse("о 05:00 зустріч", NOW).ambiguous_alt is None


def test_today_in_past_is_flagged() -> None:
    r = parse("сьогодні о 9 нарада", NOW)
    assert r.in_past


def test_date_without_time() -> None:
    r = parse("25 грудня привітати маму", NOW)
    assert r.has_date and not r.has_time
    assert r.when is not None and r.when.date() == dt.date(2026, 12, 25)


def test_past_date_without_year_rolls_to_next_year() -> None:
    r = parse("1 грудня свято", NOW)
    assert r.when is not None and r.when.date() == dt.date(2027, 12, 1)


@pytest.mark.parametrize("text", ["32.13 щось", "31.02 щось", "о 25:00 щось", "at 13pm thing"])
def test_invalid_dates_are_not_parsed(text: str) -> None:
    r = parse(text, NOW)
    assert r.when is None or r.when.hour != 25
    # 31.02 / 32.13 must never produce an impossible date
    if r.when is not None:
        assert r.when.date() != dt.date(2026, 2, 31)


# ---------------------------------------------------------------- Russian (stage 3)
@pytest.mark.parametrize(
    ("text", "title", "when"),
    [
        ("завтра в 10 позвонить клиенту", "Позвонить клиенту", D(2026, 12, 8, 10)),
        ("Напомни в пятницу вечером забрать посылку", "Забрать посылку", D(2026, 12, 11, 19)),
        ("через 2 часа выключить духовку", "Выключить духовку", D(2026, 12, 7, 13, 20)),
        ("послезавтра в 18:30 тренировка", "Тренировка", D(2026, 12, 9, 18, 30)),
        ("сегодня в 20:00 позвонить маме", "Позвонить маме", D(2026, 12, 7, 20)),
        ("в пятницу в 18 часов встреча", "Встреча", D(2026, 12, 11, 18)),
    ],
)
def test_russian_dates(text: str, title: str, when: dt.datetime) -> None:
    r = parse(text, NOW)
    assert (r.text, r.when) == (title, when)


@pytest.mark.parametrize(
    ("text", "freq", "extra"),
    [
        ("каждый понедельник в 9 планёрка", "WEEKLY", {"BYDAY": "MO"}),
        ("по вторникам и четвергам в 19 английский", "WEEKLY", {"BYDAY": "TU,TH"}),
        ("каждый день в 8 таблетки", "DAILY", {}),
        ("каждый месяц 15 числа аренда", "MONTHLY", {"BYMONTHDAY": "15"}),
        ("кожен понеділок о 9 планерка", "WEEKLY", {"BYDAY": "MO"}),  # stage 1 bug: «кожен» was not matched
        ("кожен місяць 1 числа оренда", "MONTHLY", {"BYMONTHDAY": "1"}),
    ],
)
def test_russian_and_fixed_ukrainian_recurrence(text: str, freq: str, extra: dict[str, str]) -> None:
    r = parse(text, NOW)
    assert r.rrule is not None
    parts = rule_parts(r.rrule)
    assert parts["FREQ"] == freq and all(parts[k] == v for k, v in extra.items())


@pytest.mark.parametrize(
    "text",
    ["купить молоко в 2 магазинах", "в 2 магазинах купить хлеб завтра", "завтра в 5 комнатах убрать"],
)
def test_russian_counts_are_not_times(text: str) -> None:
    r = parse(text, NOW)
    assert not r.has_time and r.ambiguous_alt is None
