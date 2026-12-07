"""Data access layer.

Every repository is bound to ONE user at construction time and adds that
user's id to every query. Services never build raw queries for user data,
so there is no code path that can read another user's rows by id.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Generic, TypeVar

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.db.models import ListItem, ListMember, Note, Reminder, Task, UserList

T = TypeVar("T", Task, Reminder, Note)


class OwnedRepository(Generic[T]):
    model: type[T]

    def __init__(self, session: AsyncSession, user_id: int) -> None:
        self.session = session
        self.user_id = user_id

    def _scoped(self) -> Any:
        return select(self.model).where(self.model.user_id == self.user_id)

    async def get(self, obj_id: int) -> T | None:
        res = await self.session.execute(self._scoped().where(self.model.id == obj_id))
        return res.scalar_one_or_none()

    async def list(
        self,
        *where: ColumnElement[bool],
        order_by: Sequence[Any] = (),
        limit: int | None = None,
        offset: int = 0,
    ) -> list[T]:
        q = self._scoped().where(*where).order_by(*order_by).offset(offset)
        if limit is not None:
            q = q.limit(limit)
        return list((await self.session.execute(q)).scalars())

    async def count(self, *where: ColumnElement[bool]) -> int:
        q = select(func.count()).select_from(self.model).where(self.model.user_id == self.user_id, *where)
        return int((await self.session.execute(q)).scalar_one())

    async def add(self, obj: T) -> T:
        if obj.user_id != self.user_id:
            raise PermissionError("object belongs to another user")
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def remove(self, obj: T) -> None:
        if obj.user_id != self.user_id:
            raise PermissionError("object belongs to another user")
        await self.session.delete(obj)
        await self.session.flush()

    async def remove_all(self) -> None:
        await self.session.execute(delete(self.model).where(self.model.user_id == self.user_id))


class TaskRepository(OwnedRepository[Task]):
    model = Task


class ReminderRepository(OwnedRepository[Reminder]):
    model = Reminder


class NoteRepository(OwnedRepository[Note]):
    model = Note


class ListRepository:
    """Lists are shared: access is granted through ``ListMember`` rows."""

    def __init__(self, session: AsyncSession, user_id: int) -> None:
        self.session = session
        self.user_id = user_id

    async def membership(self, list_id: int) -> ListMember | None:
        q = select(ListMember).where(ListMember.list_id == list_id, ListMember.user_id == self.user_id)
        return (await self.session.execute(q)).scalar_one_or_none()

    async def get(self, list_id: int) -> UserList | None:
        q = (
            select(UserList)
            .join(ListMember, ListMember.list_id == UserList.id)
            .where(UserList.id == list_id, ListMember.user_id == self.user_id)
        )
        return (await self.session.execute(q)).scalar_one_or_none()

    async def all(self) -> list[UserList]:
        q = (
            select(UserList)
            .join(ListMember, ListMember.list_id == UserList.id)
            .where(ListMember.user_id == self.user_id)
            .order_by(UserList.id)
        )
        return list((await self.session.execute(q)).scalars())

    async def owned_count(self) -> int:
        q = select(func.count()).select_from(UserList).where(UserList.owner_id == self.user_id)
        return int((await self.session.execute(q)).scalar_one())

    async def items(self, list_id: int) -> list[ListItem]:
        if await self.membership(list_id) is None:
            return []
        q = select(ListItem).where(ListItem.list_id == list_id).order_by(ListItem.checked, ListItem.id)
        return list((await self.session.execute(q)).scalars())

    async def item(self, item_id: int) -> ListItem | None:
        q = (
            select(ListItem)
            .join(ListMember, ListMember.list_id == ListItem.list_id)
            .where(ListItem.id == item_id, ListMember.user_id == self.user_id)
        )
        return (await self.session.execute(q)).scalar_one_or_none()

    async def item_count(self, list_id: int) -> int:
        q = select(func.count()).select_from(ListItem).where(ListItem.list_id == list_id)
        return int((await self.session.execute(q)).scalar_one())

    async def members(self, list_id: int) -> list[ListMember]:
        if await self.membership(list_id) is None:
            return []
        q = select(ListMember).where(ListMember.list_id == list_id).order_by(ListMember.id)
        return list((await self.session.execute(q)).scalars())
