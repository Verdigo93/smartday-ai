from aiogram.fsm.state import State, StatesGroup


class Form(StatesGroup):
    tz_manual = State()
    task_title = State()
    task_rename = State()
    reminder_text = State()
    list_items = State()
    list_title = State()
    note_text = State()
    time_typed = State()
