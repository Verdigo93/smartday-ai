"""Undo support: every mutating action stores the operations that revert it.

Operations (JSON):
    {"op": "delete", "model": "task", "id": 5}            # undo a creation
    {"op": "insert", "model": "task", "data": {...}}      # undo a deletion
    {"op": "update", "model": "task", "id": 5, "values": {...}}

Execution re-checks ownership for every row, so even a tampered log entry
cannot touch another user's data.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.config import get_settings
from smartday.db.models import Base, ListItem, ListMember, Note, Reminder, Task, UndoEntry

OWNED: dict[str, type[Task] | type[Reminder] | type[Note]] = {"task": Task, "reminder": Reminder, "note": Note}
MODELS: dict[str, type[Base]] = {**OWNED, "list_item": ListItem}
_MAX_ENTRIES = 20


def _enc(v: Any) -> Any:
    if isinstance(v, dt.datetime):
        return {"__dt": v.isoformat()}
    if isinstance(v, dt.time):
        return {"__t": v.isoformat()}
    return v


def _dec(v: Any) -> Any:
    if isinstance(v, dict) and "__dt" in v:
        return dt.datetime.fromisoformat(v["__dt"])
    if isinstance(v, dict) and "__t" in v:
        return dt.time.fromisoformat(v["__t"])
    return v


def snapshot(obj: Base) -> dict[str, Any]:
    return {c.key: _enc(getattr(obj, c.key)) for c in obj.__table__.columns}  # type: ignore[attr-defined]


def model_name(obj: Base) -> str:
    for name, model in MODELS.items():
        if isinstance(obj, model):
            return name
    raise ValueError(type(obj))


def op_delete(obj: Base) -> dict[str, Any]:
    return {"op": "delete", "model": model_name(obj), "id": obj.id}  # type: ignore[attr-defined]


def op_insert(obj: Base) -> dict[str, Any]:
    return {"op": "insert", "model": model_name(obj), "data": snapshot(obj)}


def op_update(obj: Base, *fields: str) -> dict[str, Any]:
    return {
        "op": "update",
        "model": model_name(obj),
        "id": obj.id,  # type: ignore[attr-defined]
        "values": {f: _enc(getattr(obj, f)) for f in fields},
    }


async def record(session: AsyncSession, user_id: int, label: str, ops: list[dict[str, Any]]) -> None:
    if not ops:
        return
    session.add(UndoEntry(user_id=user_id, label=label, ops=ops))
    await session.flush()
    # keep the log short
    ids = (
        await session.execute(
            select(UndoEntry.id).where(UndoEntry.user_id == user_id).order_by(UndoEntry.id.desc()).offset(_MAX_ENTRIES)
        )
    ).scalars().all()
    if ids:
        await session.execute(delete(UndoEntry).where(UndoEntry.id.in_(ids)))


async def _allowed(session: AsyncSession, user_id: int, model: str, row_or_data: Any) -> bool:
    get = (lambda k: row_or_data.get(k)) if isinstance(row_or_data, dict) else (lambda k: getattr(row_or_data, k))
    if model in OWNED:
        return get("user_id") == user_id
    if model == "list_item":
        q = select(ListMember.id).where(ListMember.list_id == get("list_id"), ListMember.user_id == user_id)
        return (await session.execute(q)).first() is not None
    return False


async def undo_last(session: AsyncSession, user_id: int, now: dt.datetime | None = None) -> str | None:
    """Revert the latest action. Returns its label, or None if nothing to undo."""
    now = now or dt.datetime.now(dt.UTC)
    window = dt.timedelta(minutes=get_settings().undo_window_minutes)
    entry = (
        await session.execute(
            select(UndoEntry).where(UndoEntry.user_id == user_id).order_by(UndoEntry.id.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if entry is None or now - entry.created_at > window:
        return None
    for op in entry.ops:
        model = MODELS.get(op.get("model", ""))
        if model is None:
            continue
        if op["op"] == "insert":
            data = {k: _dec(v) for k, v in op["data"].items()}
            if not await _allowed(session, user_id, op["model"], data):
                continue
            if await session.get(model, data["id"]) is None:
                session.add(model(**data))
                await session.flush()
        else:
            row = await session.get(model, op["id"])
            if row is None or not await _allowed(session, user_id, op["model"], row):
                continue
            if op["op"] == "delete":
                await session.delete(row)
            elif op["op"] == "update":
                for k, v in op["values"].items():
                    if k in ("id", "user_id", "list_id"):
                        continue
                    setattr(row, k, _dec(v))
            await session.flush()
    label = entry.label
    await session.delete(entry)
    await session.flush()
    return label
