"""Personal notes."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from smartday.config import get_settings
from smartday.db.models import Note, User
from smartday.repositories import NoteRepository
from smartday.services import metrics, undo
from smartday.services.errors import InvalidInput, LimitExceeded, NotFound

MAX_NOTE = 4000


class NoteService:
    def __init__(self, session: AsyncSession, user: User) -> None:
        self.session = session
        self.user = user
        self.repo = NoteRepository(session, user.id)

    async def create(self, text: str) -> Note:
        text = text.strip()
        if not text:
            raise InvalidInput("err.empty")
        if len(text) > MAX_NOTE:
            raise InvalidInput("err.too_long", limit=MAX_NOTE)
        if await self.repo.count() >= get_settings().max_notes_per_user:
            raise LimitExceeded()
        note = await self.repo.add(Note(user_id=self.user.id, text=text))
        await undo.record(self.session, self.user.id, "note_created", [undo.op_delete(note)])
        await metrics.incr(self.session, metrics.NOTE_CREATED)
        return note

    async def get(self, note_id: int) -> Note:
        note = await self.repo.get(note_id)
        if note is None:
            raise NotFound()
        return note

    async def page(self, limit: int, offset: int = 0) -> list[Note]:
        return await self.repo.list(order_by=[Note.id.desc()], limit=limit, offset=offset)

    async def count(self) -> int:
        return await self.repo.count()

    async def delete(self, note_id: int) -> None:
        note = await self.get(note_id)
        await undo.record(self.session, self.user.id, "note_deleted", [undo.op_insert(note)])
        await self.repo.remove(note)
