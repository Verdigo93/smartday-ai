"""Database models.

Conventions:
* All timestamps are stored as timezone-aware UTC (``UTCDateTime()``).
* Every user-owned row carries ``user_id``; repositories always filter by it.
* Shared lists are the only cross-user objects; access goes through ``ListMember``.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy import true as sa_true
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import DateTime, TypeDecorator


class UTCDateTime(TypeDecorator[dt.datetime]):
    """Always store UTC and always return timezone-aware UTC datetimes.

    PostgreSQL keeps the timezone natively; SQLite (tests) drops it, so we
    normalise on the way in and re-attach UTC on the way out.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: dt.datetime | None, dialect: Dialect) -> dt.datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime passed to UTCDateTime")
        value = value.astimezone(dt.UTC)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value: dt.datetime | None, dialect: Dialect) -> dt.datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # Telegram user id
    language: Mapped[str] = mapped_column(String(8), default="uk")
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Kyiv")
    onboarded: Mapped[bool] = mapped_column(Boolean, default=False)
    quiet_start: Mapped[dt.time | None] = mapped_column(Time, nullable=True)
    quiet_end: Mapped[dt.time | None] = mapped_column(Time, nullable=True)
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)  # user blocked the bot
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_active_at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)

    # Digests (local wall-clock times; NULL = turned off) and their next fire moments in UTC
    morning_at: Mapped[dt.time | None] = mapped_column(Time, nullable=True, default=dt.time(8, 0))
    evening_at: Mapped[dt.time | None] = mapped_column(Time, nullable=True, default=dt.time(21, 0))
    weekly_digest: Mapped[bool] = mapped_column(Boolean, default=True, server_default=sa_true())
    next_morning_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    next_evening_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    next_weekly_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (Index("ix_tasks_user_done", "user_id", "done"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(16), default="other")
    priority: Mapped[int] = mapped_column(SmallInteger, default=2)  # 1 low, 2 normal, 3 high
    due_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)  # due date without a time
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)

    reminders: Mapped[list[Reminder]] = relationship(back_populates="task", passive_deletes=True)


class Reminder(Base):
    """A one-off or recurring reminder.

    ``rrule`` is an RFC 5545 rule whose DTSTART is *naive local time* in the
    owner's timezone, so "every day at 10:00" stays 10:00 across DST changes.
    ``next_run_at`` is the next fire moment in UTC; the worker polls on it.
    ``locked_until`` is a short lease taken by a worker while delivering.
    """

    __tablename__ = "reminders"
    __table_args__ = (Index("ix_reminders_due", "status", "next_run_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[int | None] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), nullable=True, index=True
    )
    text: Mapped[str] = mapped_column(String(500))
    rrule: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_run_at: Mapped[dt.datetime] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(16), default="active")  # active|fired|done|paused
    locked_until: Mapped[dt.datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_sent_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    send_attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)

    task: Mapped[Task | None] = relationship(back_populates="reminders")


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)


class UserList(Base):
    """A list (shopping list or any checklist) that can be shared."""

    __tablename__ = "lists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(100))
    invite_token: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)

    members: Mapped[list[ListMember]] = relationship(passive_deletes=True)
    items: Mapped[list[ListItem]] = relationship(passive_deletes=True)


class ListMember(Base):
    __tablename__ = "list_members"
    __table_args__ = (UniqueConstraint("list_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), default="editor")  # owner|editor
    joined_at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ListItem(Base):
    __tablename__ = "list_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String(200))
    checked: Mapped[bool] = mapped_column(Boolean, default=False)
    added_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)


class UndoEntry(Base):
    """Inverse operation for the user's latest action (see services/undo.py)."""

    __tablename__ = "undo_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(32))
    ops: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)


class FsmRecord(Base):
    """Persistent aiogram FSM state, so dialogs survive restarts without Redis."""

    __tablename__ = "fsm_state"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    state: Mapped[str | None] = mapped_column(String(200), nullable=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[dt.datetime] = mapped_column(
        UTCDateTime(), default=utcnow, onupdate=utcnow
    )


class AiUsage(Base):
    """How many AI requests a user made on a given local day (daily cost limit)."""

    __tablename__ = "ai_usage"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    limit_notified: Mapped[bool] = mapped_column(Boolean, default=False)


class Metric(Base):
    """Anonymous daily counters for the admin panel (no user ids, no content)."""

    __tablename__ = "metrics"

    day: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


class ErrorEvent(Base):
    """An unexpected error: where and what type. Never the message text or user data."""

    __tablename__ = "error_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    source: Mapped[str] = mapped_column(String(16))  # bot | worker
    kind: Mapped[str] = mapped_column(String(80))  # exception class name
    place: Mapped[str] = mapped_column(String(80))  # handler / step name


class Heartbeat(Base):
    """Latest status reported by a background process (e.g. the worker)."""

    __tablename__ = "heartbeats"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    at: Mapped[dt.datetime] = mapped_column(UTCDateTime(), default=utcnow)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
