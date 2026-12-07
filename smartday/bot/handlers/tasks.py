"""Task screens and actions."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from smartday.bot import keyboards as K
from smartday.bot import smart, views
from smartday.bot.callbacks import QuickCb, TaskCb
from smartday.bot.states import Form
from smartday.db.models import User
from smartday.i18n import Translator, esc
from smartday.parsing.recurrence import local_now
from smartday.services.tasks import TaskService

router = Router(name="tasks")


@router.callback_query(TaskCb.filter(F.a == "open"))
async def open_task(cq: CallbackQuery, callback_data: TaskCb, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await state.clear()
    task = await TaskService(session, user).get(callback_data.id)
    await views.show(cq, await views.task_card(session, user, tr, task, callback_data.page))


@router.callback_query(TaskCb.filter(F.a.in_({"done", "reopen"})))
async def toggle_done(cq: CallbackQuery, callback_data: TaskCb, session: AsyncSession, user: User, tr: Translator) -> None:
    task = await TaskService(session, user).set_done(callback_data.id, done=callback_data.a == "done")
    if callback_data.v == "day":
        await views.show(cq, await views.day(session, user, tr))
    else:
        await views.show(cq, await views.task_card(session, user, tr, task, callback_data.page))


@router.callback_query(TaskCb.filter(F.a == "del"))
async def ask_delete(cq: CallbackQuery, callback_data: TaskCb, session: AsyncSession, user: User, tr: Translator) -> None:
    task = await TaskService(session, user).get(callback_data.id)
    await views.show(
        cq,
        (
            tr("tasks.confirm_delete", title=esc(task.title)),
            K.confirm(tr, TaskCb(a="delok", id=task.id), TaskCb(a="open", id=task.id)),
        ),
    )


@router.callback_query(TaskCb.filter(F.a == "delok"))
async def delete(cq: CallbackQuery, callback_data: TaskCb, session: AsyncSession, user: User, tr: Translator) -> None:
    await TaskService(session, user).delete(callback_data.id)
    text, markup = await views.tasks(session, user, tr)
    await views.show(cq, (tr("deleted") + "\n\n" + text, K.kb([[K.btn(tr("btn.undo"), K.UndoCb())], *markup.inline_keyboard])))


@router.callback_query(TaskCb.filter(F.a == "cat"))
async def pick_cat(cq: CallbackQuery, callback_data: TaskCb, tr: Translator) -> None:
    await views.show(cq, (tr("tasks.pick_cat"), K.categories(tr, callback_data.id)))


@router.callback_query(TaskCb.filter(F.a == "setcat"))
async def set_cat(cq: CallbackQuery, callback_data: TaskCb, session: AsyncSession, user: User, tr: Translator) -> None:
    task = await TaskService(session, user).update(callback_data.id, category=callback_data.v)
    await views.show(cq, await views.task_card(session, user, tr, task))


@router.callback_query(TaskCb.filter(F.a == "prio"))
async def pick_prio(cq: CallbackQuery, callback_data: TaskCb, tr: Translator) -> None:
    await views.show(cq, (tr("tasks.pick_prio"), K.priorities(tr, callback_data.id)))


@router.callback_query(TaskCb.filter(F.a == "setprio"))
async def set_prio(cq: CallbackQuery, callback_data: TaskCb, session: AsyncSession, user: User, tr: Translator) -> None:
    task = await TaskService(session, user).update(callback_data.id, priority=int(callback_data.v))
    await views.show(cq, await views.task_card(session, user, tr, task))


@router.callback_query(TaskCb.filter(F.a == "date"))
async def pick_date(cq: CallbackQuery, callback_data: TaskCb, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await TaskService(session, user).get(callback_data.id)  # ownership check
    await state.set_state(None)
    await state.set_data({"cal": {"target": "task", "id": callback_data.id}})
    today = local_now(user.timezone).date()
    await views.show(cq, (tr("tasks.pick_date"), K.calendar_kb(tr, today.year, today.month, today, allow_no_date=True)))


@router.callback_query(TaskCb.filter(F.a == "rename"))
async def ask_rename(cq: CallbackQuery, callback_data: TaskCb, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    await TaskService(session, user).get(callback_data.id)
    await state.set_state(Form.task_rename)
    await state.set_data({"task_id": callback_data.id})
    await views.show(cq, (tr("tasks.ask_rename"), K.cancel_only(tr)))


@router.message(Form.task_rename, F.text)
async def rename(message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    data = await state.get_data()
    task = await TaskService(session, user).update(int(data["task_id"]), title=message.text or "")
    await state.clear()
    await views.show(message, await views.task_card(session, user, tr, task))


@router.callback_query(QuickCb.filter(F.a == "newtask"))
async def ask_new(cq: CallbackQuery, tr: Translator, state: FSMContext) -> None:
    await state.set_state(Form.task_title)
    await state.set_data({})
    await views.show(cq, (tr("tasks.ask_title"), K.cancel_only(tr)))


@router.message(Form.task_title, F.text)
async def create(message: Message, session: AsyncSession, user: User, tr: Translator, state: FSMContext) -> None:
    out = await smart.from_text(session, user, tr, message.text or "", kind="task")
    await out.apply_state(state)
    await message.answer(out.text, reply_markup=out.markup)
