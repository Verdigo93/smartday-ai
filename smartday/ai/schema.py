"""The only thing a language model may return: a small, strictly validated action plan.

Two layers of protection:

1. ``PLAN_JSON_SCHEMA`` is sent to the provider (structured outputs), so the model
   is constrained to this shape at generation time.
2. ``parse_plan`` re-validates the result with Pydantic (lengths, ranges, formats,
   per-intent required fields) before anything is executed. Providers strip some
   constraints (min/max, string lengths) from the schema, so this second check is
   the one we rely on.

The plan never contains user ids, database ids or free-form commands. The executor
(``smartday.bot.assistant``) maps each intent onto existing user-scoped services.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Intent = Literal[
    "create_task",
    "create_reminder",
    "add_to_list",
    "create_note",
    "show_today",
    "show_tasks",
    "show_reminders",
    "show_list",
    "complete_task",
    "delete_task",
    "delete_reminder",
    "clarify",
    "unsupported",
]
INTENTS: tuple[str, ...] = Intent.__args__  # type: ignore[attr-defined]
WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
FREQS = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
MAX_ACTIONS = 3

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class PlanError(ValueError):
    """The model output is not a valid plan. The caller falls back to the offline parser."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Repeat(_Strict):
    freq: Literal["DAILY", "WEEKLY", "MONTHLY", "YEARLY"]
    interval: int = Field(ge=1, le=366)
    weekdays: list[Literal["MO", "TU", "WE", "TH", "FR", "SA", "SU"]] = Field(max_length=7)
    monthday: int | None = Field(ge=-1, le=31)

    @field_validator("monthday")
    @classmethod
    def _no_zero(cls, v: int | None) -> int | None:
        if v == 0:
            raise ValueError("monthday 0")
        return v

    @model_validator(mode="after")
    def _consistent(self) -> Repeat:
        if self.weekdays and self.freq != "WEEKLY":
            raise ValueError("weekdays only for WEEKLY")
        if self.monthday is not None and self.freq not in ("MONTHLY", "YEARLY"):
            raise ValueError("monthday only for MONTHLY/YEARLY")
        self.weekdays = list(dict.fromkeys(self.weekdays))
        return self


class Action(_Strict):
    intent: Intent
    title: str | None = Field(max_length=500)
    date: dt.date | None
    time: str | None
    repeat: Repeat | None
    items: list[str] | None = Field(max_length=50)
    list_name: str | None = Field(max_length=100)
    query: str | None = Field(max_length=100)
    message: str | None = Field(max_length=400)

    @field_validator("date", mode="before")
    @classmethod
    def _iso_date(cls, v: Any) -> Any:
        if isinstance(v, str) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            raise ValueError("date must be YYYY-MM-DD")
        return v

    @field_validator("time")
    @classmethod
    def _hhmm(cls, v: str | None) -> str | None:
        if v is not None and not _TIME_RE.match(v):
            raise ValueError("time must be HH:MM (24h)")
        return v

    @field_validator("items")
    @classmethod
    def _items(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        out = [i.strip()[:200] for i in v if i and i.strip()]
        return out

    @field_validator("title", "list_name", "query", "message")
    @classmethod
    def _empty_is_none(cls, v: str | None) -> str | None:
        return v or None

    @model_validator(mode="after")
    def _required_per_intent(self) -> Action:
        need = {
            "create_task": self.title,
            "create_reminder": self.title,
            "create_note": self.title,
            "add_to_list": self.items,
            "complete_task": self.query,
            "delete_task": self.query,
            "delete_reminder": self.query,
            "clarify": self.message,
        }
        if self.intent in need and not need[self.intent]:
            raise ValueError(f"{self.intent}: required field missing")
        if self.repeat is not None:
            if self.intent not in ("create_task", "create_reminder"):
                raise ValueError("repeat only for create_task/create_reminder")
            if self.time is None:
                raise ValueError("repeat needs a time")
            if self.repeat.freq == "YEARLY" and self.date is None:
                raise ValueError("yearly repeat needs a date")
        return self

    @property
    def clock(self) -> dt.time | None:
        if self.time is None:
            return None
        h, m = self.time.split(":")
        return dt.time(int(h), int(m))


class Plan(_Strict):
    actions: list[Action] = Field(min_length=1, max_length=MAX_ACTIONS)


def parse_plan(raw: str | dict[str, Any]) -> Plan:
    """Validate a model response. Raises ``PlanError`` with a short, text-free reason."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
        return Plan.model_validate(data)
    except (ValidationError, ValueError, TypeError) as e:
        raise PlanError(type(e).__name__) from e


# ------------------------------------------------------------------ JSON Schema for providers
def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


_REPEAT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "freq": {"type": "string", "enum": list(FREQS)},
        "interval": {"type": "integer", "description": "1 = every period, 2 = every other period"},
        "weekdays": {"type": "array", "items": {"type": "string", "enum": list(WEEKDAYS)}},
        "monthday": _nullable({"type": "integer", "description": "1..31, or -1 for the last day of the month"}),
    },
    "required": ["freq", "interval", "weekdays", "monthday"],
    "additionalProperties": False,
}

_ACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": list(INTENTS)},
        "title": _nullable({"type": "string"}),
        "date": _nullable({"type": "string", "description": "YYYY-MM-DD in the user's local time"}),
        "time": _nullable({"type": "string", "description": "HH:MM, 24-hour, user's local time"}),
        "repeat": _nullable(_REPEAT_SCHEMA),
        "items": _nullable({"type": "array", "items": {"type": "string"}}),
        "list_name": _nullable({"type": "string"}),
        "query": _nullable({"type": "string"}),
        "message": _nullable({"type": "string"}),
    },
    "required": ["intent", "title", "date", "time", "repeat", "items", "list_name", "query", "message"],
    "additionalProperties": False,
}

PLAN_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"actions": {"type": "array", "items": _ACTION_SCHEMA}},
    "required": ["actions"],
    "additionalProperties": False,
}
