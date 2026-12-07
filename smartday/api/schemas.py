"""Request / response models of the Mini App API. All times are the user's local wall-clock times."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Category = Literal["work", "personal", "home", "health", "study", "shopping", "other"]


class Me(BaseModel):
    id: int
    first_name: str
    language: str
    timezone: str
    now: str  # local "YYYY-MM-DDTHH:MM"
    demo_mode: bool


class TaskOut(BaseModel):
    id: int
    title: str
    category: str
    priority: int
    done: bool
    date: str | None  # local YYYY-MM-DD
    time: str | None  # local HH:MM, None for all-day / undated
    overdue: bool
    has_reminder: bool


class ReminderOut(BaseModel):
    id: int
    text: str
    date: str
    time: str
    repeats: bool


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    category: Category = "other"
    priority: int = Field(default=2, ge=1, le=3)
    date: dt.date | None = None
    time: dt.time | None = None
    remind: bool = False

    @model_validator(mode="after")
    def _time_needs_date(self) -> TaskIn:
        if self.time is not None and self.date is None:
            raise ValueError("time without date")
        return self


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    category: Category | None = None
    priority: int | None = Field(default=None, ge=1, le=3)
    done: bool | None = None
    # due date: send "set_due": true with date/time (date null = remove the due date)
    set_due: bool = False
    date: dt.date | None = None
    time: dt.time | None = None
    remind: bool = False


class DayCount(BaseModel):
    tasks: int = 0
    done: int = 0
    reminders: int = 0


class Calendar(BaseModel):
    month: str
    days: dict[str, DayCount]


class Day(BaseModel):
    date: str
    tasks: list[TaskOut]
    reminders: list[ReminderOut]


class Week(BaseModel):
    start: str
    end: str
    created: int
    completed: int
    planned: int
    planned_done: int
    per_day: list[int]
    top_categories: list[tuple[str, int]]
    notes: int
    prev_completed: int
    overdue_now: int
    streak: int
    can_go_back: bool


class Dashboard(BaseModel):
    today: list[TaskOut]
    overdue: list[TaskOut]
    reminders: list[ReminderOut]
    done_today: int
    week: Week


class ListOut(BaseModel):
    id: int
    title: str
    owned: bool
    items: int
    checked: int


class ItemOut(BaseModel):
    id: int
    text: str
    checked: bool


class ListDetail(BaseModel):
    id: int
    title: str
    owned: bool
    items: list[ItemOut]


class TitleIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)


class ItemsIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
