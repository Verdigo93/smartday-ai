"""Shopping lists / checklists with sharing via invite links."""

from __future__ import annotations

import re
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.config import get_settings
from smartday.db.models import ListItem, ListMember, User, UserList
from smartday.repositories import ListRepository
from smartday.services import metrics, undo
from smartday.services.errors import Forbidden, InvalidInput, LimitExceeded, NotFound

MAX_TITLE = 100
MAX_ITEM = 200
MAX_MEMBERS = 20

_SPLIT = re.compile(r"\s*(?:[,;\n]|\s(?:і|й|та|и|and|&)\s)\s*", re.IGNORECASE)


def split_items(text: str) -> list[str]:
    """'milk, eggs and bread' -> ['Milk', 'Eggs', 'Bread']"""
    parts = [p.strip(" .-•*\t") for p in _SPLIT.split(text)]
    out = []
    for p in parts:
        if p:
            out.append(p[:1].upper() + p[1:])
    return out


class ListService:
    def __init__(self, session: AsyncSession, user: User) -> None:
        self.session = session
        self.user = user
        self.repo = ListRepository(session, user.id)

    async def create(self, title: str) -> UserList:
        title = " ".join(title.split())
        if not title or len(title) > MAX_TITLE:
            raise InvalidInput("err.too_long", limit=MAX_TITLE)
        if await self.repo.owned_count() >= get_settings().max_lists_per_user:
            raise LimitExceeded()
        lst = UserList(owner_id=self.user.id, title=title)
        self.session.add(lst)
        await self.session.flush()
        self.session.add(ListMember(list_id=lst.id, user_id=self.user.id, role="owner"))
        await self.session.flush()
        return lst

    async def ensure_default(self, title: str) -> UserList:
        lists = await self.repo.all()
        return lists[0] if lists else await self.create(title)

    async def all(self) -> list[UserList]:
        return await self.repo.all()

    async def get(self, list_id: int) -> UserList:
        lst = await self.repo.get(list_id)
        if lst is None:
            raise NotFound()
        return lst

    async def items(self, list_id: int) -> list[ListItem]:
        await self.get(list_id)
        return await self.repo.items(list_id)

    async def add_items(self, list_id: int, text: str) -> list[ListItem]:
        await self.get(list_id)
        names = split_items(text)
        if not names:
            raise InvalidInput("err.empty")
        if any(len(n) > MAX_ITEM for n in names):
            raise InvalidInput("err.too_long", limit=MAX_ITEM)
        if await self.repo.item_count(list_id) + len(names) > get_settings().max_items_per_list:
            raise LimitExceeded()
        items = [ListItem(list_id=list_id, text=n, added_by=self.user.id) for n in names]
        self.session.add_all(items)
        await self.session.flush()
        await undo.record(self.session, self.user.id, "items_added", [undo.op_delete(i) for i in items])
        await metrics.incr(self.session, metrics.LIST_ITEMS, len(items))
        return items

    async def _item(self, item_id: int) -> ListItem:
        item = await self.repo.item(item_id)
        if item is None:
            raise NotFound()
        return item

    async def toggle(self, item_id: int) -> ListItem:
        item = await self._item(item_id)
        await undo.record(self.session, self.user.id, "item_toggled", [undo.op_update(item, "checked")])
        item.checked = not item.checked
        await self.session.flush()
        return item

    async def delete_item(self, item_id: int) -> None:
        item = await self._item(item_id)
        await undo.record(self.session, self.user.id, "item_deleted", [undo.op_insert(item)])
        await self.session.delete(item)
        await self.session.flush()

    async def clear_checked(self, list_id: int) -> int:
        items = [i for i in await self.items(list_id) if i.checked]
        await undo.record(self.session, self.user.id, "items_cleared", [undo.op_insert(i) for i in items])
        for i in items:
            await self.session.delete(i)
        await self.session.flush()
        return len(items)

    async def _owned(self, list_id: int) -> UserList:
        lst = await self.get(list_id)
        if lst.owner_id != self.user.id:
            raise Forbidden()
        return lst

    async def invite_token(self, list_id: int, regenerate: bool = False) -> str:
        lst = await self._owned(list_id)
        if lst.invite_token is None or regenerate:
            lst.invite_token = secrets.token_urlsafe(12)
            await self.session.flush()
        return lst.invite_token

    async def join(self, token: str) -> tuple[UserList, bool]:
        """Join a list by invite token. Returns (list, newly_joined)."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,32}", token or ""):
            raise NotFound("err.invite_invalid")
        lst = (await self.session.execute(select(UserList).where(UserList.invite_token == token))).scalar_one_or_none()
        if lst is None:
            raise NotFound("err.invite_invalid")
        if await self.repo.membership(lst.id) is not None:
            return lst, False
        members = (await self.session.execute(select(ListMember).where(ListMember.list_id == lst.id))).scalars().all()
        if len(members) >= MAX_MEMBERS:
            raise LimitExceeded()
        self.session.add(ListMember(list_id=lst.id, user_id=self.user.id, role="editor"))
        await self.session.flush()
        return lst, True

    async def members(self, list_id: int) -> list[ListMember]:
        await self.get(list_id)
        return await self.repo.members(list_id)

    async def leave(self, list_id: int) -> None:
        lst = await self.get(list_id)
        if lst.owner_id == self.user.id:
            raise Forbidden("err.owner_cannot_leave")
        member = await self.repo.membership(list_id)
        if member is not None:
            await self.session.delete(member)
            await self.session.flush()

    async def remove_member(self, list_id: int, member_user_id: int) -> None:
        await self._owned(list_id)
        if member_user_id == self.user.id:
            raise Forbidden()
        row = (
            await self.session.execute(
                select(ListMember).where(ListMember.list_id == list_id, ListMember.user_id == member_user_id)
            )
        ).scalar_one_or_none()
        if row is not None:
            await self.session.delete(row)
            await self.session.flush()

    async def rename(self, list_id: int, title: str) -> UserList:
        lst = await self._owned(list_id)
        title = " ".join(title.split())
        if not title or len(title) > MAX_TITLE:
            raise InvalidInput("err.too_long", limit=MAX_TITLE)
        lst.title = title
        await self.session.flush()
        return lst

    async def delete(self, list_id: int) -> None:
        lst = await self._owned(list_id)
        await self.session.delete(lst)
        await self.session.flush()
