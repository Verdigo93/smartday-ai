"""Typed callback data (Telegram limits callback_data to 64 bytes, so prefixes are short)."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData


class Nav(CallbackData, prefix="n"):
    to: str  # menu | tasks | done | rems | lists | notes | day | set
    page: int = 0


class TaskCb(CallbackData, prefix="t"):
    a: str  # open|done|reopen|del|delok|cat|setcat|prio|setprio|date|rename
    id: int
    v: str = ""
    page: int = 0


class RemCb(CallbackData, prefix="r"):
    a: str  # open|del|delok|done|s15|s60|tmr
    id: int


class ListCb(CallbackData, prefix="l"):
    a: str  # open|add|clear|share|newlink|leave|del|delok|new|more
    id: int = 0
    page: int = 0


class ItemCb(CallbackData, prefix="i"):
    a: str  # tog
    id: int
    lid: int
    page: int = 0


class NoteCb(CallbackData, prefix="o"):
    a: str  # open|del|delok|new
    id: int = 0
    page: int = 0


class SetCb(CallbackData, prefix="s"):
    a: str  # lang|setlang|tz|settz|tzman|quiet|setquiet
    v: str = ""


class CalCb(CallbackData, prefix="c"):
    a: str  # nav|day|time|type|notime|cancel|noop
    y: int = 0
    m: int = 0
    d: int = 0
    v: str = ""


class QuickCb(CallbackData, prefix="q"):
    a: str  # task|note|list|rem|cancel|ampm|tolist
    v: str = ""


class VoiceCb(CallbackData, prefix="v"):
    a: str  # run


class UndoCb(CallbackData, prefix="u"):
    a: str = "undo"


class StatsCb(CallbackData, prefix="w"):
    off: int = 0  # week offset from the current week (0, -1, -2 ...)


class DigCb(CallbackData, prefix="g"):
    a: str  # open|m|e|w|setm|sete
    v: str = ""


class DataCb(CallbackData, prefix="x"):
    a: str  # open|json|csv|ics|del|delok


class AdminCb(CallbackData, prefix="a"):
    to: str  # home|usage|system|errors


class DemoCb(CallbackData, prefix="d"):
    a: str  # run
