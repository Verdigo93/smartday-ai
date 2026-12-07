# SmartDay AI

**Your life. Organized smarter.**

SmartDay AI is a personal assistant for Telegram. It keeps your tasks, reminders,
shopping lists and notes in one chat. You write to it in plain Ukrainian or
English, for example “tomorrow at 10 call my client”, and it sorts the message
into the right place.

> Status: **Stage 1 of 6 — core version** (no AI yet). See [PROGRESS.md](PROGRESS.md).

## Features (stage 1)

- **Tasks**: create, edit, complete, delete. Each task has a category, a priority and an optional due date.
- **Reminders**: one-off or recurring (daily, weekdays, weekly on chosen days, monthly on a given day or the last day, yearly).
  Buttons on every reminder: **Done / +15 min / +1 hour / Tomorrow**.
- **Offline natural-language parser** for Ukrainian and English:
  `завтра о 10`, `через 2 години`, `кожного 1-го числа`, `Friday evening`, `every Monday and Thursday at 7pm`.
  If an hour is ambiguous (“at 5”), the bot asks whether you mean 05:00 or 17:00.
- **Shared shopping lists**: invite family members with a link, and they get a notification when someone adds items.
- **Notes**. Forward any message to the bot to save it as a task, reminder, note or list item.
- **My day** shows today's plan with a progress bar `▰▰▰▱▱ 60%`.
- **Quiet hours**: reminders that fall in the night window are held until it ends.
- **Time zones**: pick a common zone or type an IANA name or UTC offset. Reminders keep their local time when the clocks change.
- `/undo` reverts your last action. It works for tasks, reminders, notes and lists.
- **Interface**: Ukrainian and English. An inline calendar and time picker help you set dates. Buttons edit the current message instead of sending new ones, so the chat stays clean.

## Architecture

```
Telegram ──► bot (aiogram 3) ──► services ──► repositories ──► PostgreSQL
                  ▲                                                │
                  └──────── worker (reminder scheduler) ◄──────────┘
```

| Layer | Path | Responsibility |
|---|---|---|
| Handlers | `smartday/bot/handlers/` | Telegram I/O only |
| Views / keyboards | `smartday/bot/views.py`, `keyboards.py` | Screens, inline calendar |
| Services | `smartday/services/` | Business rules, validation, undo |
| Repositories | `smartday/repositories/` | Every query is bound to the current user id |
| Parsing | `smartday/parsing/` | Date parser (UA/EN), RFC 5545 recurrence, DST-safe conversion |
| Worker | `smartday/worker/` | Delivers reminders from the database |

**Reliable reminders.** The worker polls the database every 20 seconds. It claims due rows with
`SELECT … FOR UPDATE SKIP LOCKED` plus a short lease, delivers them, then advances recurring rules.
- Nothing is lost on restart, because all schedule state lives in PostgreSQL.
- Two workers never send the same reminder.
- A failed send is retried after the lease expires. If a reminder fails 5 times it is paused.
- Sending respects Telegram's broadcast limits: at most ~25 messages/s overall and 1 message/s per chat. The worker honours `RetryAfter` (HTTP 429).

**Privacy.** Logs contain ids and error types only, never the text of messages, tasks or notes.

**No Redis is needed.** Dialog state (FSM) is stored in PostgreSQL in the same transaction as the data change.

## Tech stack

Python 3.12 · aiogram 3.34 (Bot API 10.5) · SQLAlchemy 2.1 (async) · Alembic · PostgreSQL 17 ·
python-dateutil (RRULE) · pydantic-settings · Docker Compose · pytest

## Quick start (Docker)

```bash
cp .env.example .env        # set BOT_TOKEN and POSTGRES_PASSWORD
docker compose up -d --build
docker compose logs -f bot worker
```

`migrate` applies database migrations before `bot` and `worker` start.

## Development

```bash
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest --cov                                     # SQLite, no network needed
TEST_DATABASE_URL=postgresql+asyncpg://smartday:<password>@localhost:5432/smartday_test pytest
```

The test suite drives the real aiogram dispatcher through an in-memory emulation of the Telegram Bot API
(`tests/fake_telegram.py`). It covers onboarding, reminder buttons, the calendar, shared lists, data isolation,
DST and month-end edge cases, worker restarts, duplicate protection, flood control and rate limiting.

## License

All rights reserved (portfolio project).
