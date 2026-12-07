"""aiogram FSM storage backed by the main database (no Redis needed).

Dialog state survives bot restarts. While an update is being handled, the
storage reuses that update's DB session (via a context variable), so dialog
state and data changes are committed atomically in one transaction.
Outside a handler it opens its own short session.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, DefaultKeyBuilder, KeyBuilder, StorageKey
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from smartday.db.models import FsmRecord

current_session: ContextVar[AsyncSession | None] = ContextVar("smartday_current_session", default=None)


class DbStorage(BaseStorage):
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], key_builder: KeyBuilder | None = None) -> None:
        self.sessionmaker = sessionmaker
        self.key_builder = key_builder or DefaultKeyBuilder()

    def _key(self, key: StorageKey) -> str:
        return self.key_builder.build(key)

    @asynccontextmanager
    async def _session(self, write: bool) -> AsyncIterator[AsyncSession]:
        shared = current_session.get()
        if shared is not None:
            yield shared
            if write:
                await shared.flush()
            return
        async with self.sessionmaker() as s:
            yield s
            if write:
                await s.commit()

    async def set_state(self, key: StorageKey, state: str | State | None = None) -> None:
        value = state.state if isinstance(state, State) else state
        async with self._session(write=True) as s:
            rec = await s.get(FsmRecord, self._key(key))
            if rec is None:
                if value is not None:
                    s.add(FsmRecord(key=self._key(key), state=value, data={}))
            else:
                rec.state = value

    async def get_state(self, key: StorageKey) -> str | None:
        async with self._session(write=False) as s:
            rec = await s.get(FsmRecord, self._key(key))
            return rec.state if rec else None

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        async with self._session(write=True) as s:
            rec = await s.get(FsmRecord, self._key(key))
            if rec is None:
                if data:
                    s.add(FsmRecord(key=self._key(key), state=None, data=dict(data)))
            else:
                rec.data = dict(data)

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        async with self._session(write=False) as s:
            rec = await s.get(FsmRecord, self._key(key))
            return dict(rec.data) if rec and rec.data else {}

    async def close(self) -> None:
        return None
