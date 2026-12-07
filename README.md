# SmartDay AI

**Your life. Organized smarter.**

SmartDay AI is a personal assistant for Telegram. It keeps your tasks, reminders,
shopping lists and notes in one chat. You write to it in plain Ukrainian or
English, for example “tomorrow at 10 call my client”, and it sorts the message
into the right place.

> Status: **Stage 2 of 6 — AI and voice messages**. See [PROGRESS.md](PROGRESS.md).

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

## AI assistant (stage 2)

With an API key the bot understands free-form requests in Ukrainian and English:

| You write (or say) | The bot does |
|---|---|
| Remind me tomorrow at 10 AM to call my client. | Reminder for tomorrow, 10:00 |
| Add milk, eggs and bread to my shopping list. | Three items in the shared shopping list |
| Show me all my unfinished tasks. | Opens the task list |
| Remind me to pay the electricity bill on the first day of every month. | Monthly reminder, 1st at 09:00 |
| Нагадай у п'ятницю ввечері забрати посилку. | Reminder for Friday, 19:00 |
| Mark the plumber task as done / delete the gift reminder | Finds *your* matching items and asks you to confirm with a tap |

If something is missing or ambiguous ("at 5"), the bot asks a clarifying question and
remembers the original request for the answer.

**Providers.** `AI_PROVIDER=claude` (Anthropic) or `openai`, chosen in `.env`; the model is
configurable too. Without a key the bot runs in **basic mode** with the offline parser from stage 1.

**How a request is processed**

```
text ──► daily quota ──► provider (structured output, strict JSON schema)
                              │
                              ▼
                 Pydantic validation (lengths, dates, per-intent fields)
                              │ invalid / error / refusal / timeout
                              ├──────────────────────────► offline parser (basic mode)
                              ▼
              executor: whitelisted intents ──► existing user-scoped services
```

**Safety and prompt injection**

- The model never sees stored data, user ids or record ids — only the current message.
- It can return only a validated plan of up to 3 actions from a fixed list of intents. There are no bulk operations.
- Every action goes through services that are bound to the current user, so no code path can touch another user's data.
- Completing or deleting something never happens directly. The bot shows the user's own matching items, and the user taps to confirm. Deleting also asks "are you sure?".
- User text is wrapped in tags (with `<` and `>` neutralised) and marked as data in the system prompt.
- Logs contain only the intent names and error types, never the text.
- OpenAI requests are sent with `store=false`.

**Cost control.** `AI_DAILY_LIMIT` (default 30) caps AI requests per user per local day, and a voice message
counts as one request. Once the cap is reached, the bot tells the user once and switches to basic mode
until the next day. To compare costs, `claude-haiku-5-5` costs $0.10 / $0.50 per 1M input/output tokens
and `claude-opus-5-5` costs $4 / $20 (Anthropic list prices, 2026-11).

**Voice messages.** Set `VOICE_PROVIDER=openai` to transcribe voice notes with the OpenAI
transcription API (`gpt-transcribe` by default). Telegram's OGG/Opus format is accepted as is.
The bot always shows the recognised text first. It acts only after **✅ Do it**, and **📝 Note** saves the text as a note.

*Local alternative (not bundled):* [faster-whisper](https://github.com/SYSTRAN/faster-whisper) runs on
your own server with no per-minute fees and needs no system ffmpeg. The project publishes this benchmark:
the `small` model in `int8` on an 8-thread i7-12700K transcribed 13 minutes of audio in 1 min 42 s
and used about 1.5 GB of RAM. By that ratio a 30-second voice note would take a few seconds on a similar CPU.
This is an estimate and has not been measured here. Choose it if privacy matters more than an extra
~1.5–2 GB of RAM and a larger Docker image.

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
| AI | `smartday/ai/` | Providers, strict action schema, prompt, daily quota, speech-to-text |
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
python-dateutil (RRULE) · pydantic-settings · Anthropic / OpenAI SDKs (optional) · Docker Compose · pytest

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

AI tests use fake providers and stub SDK clients, so **no API calls and no costs** are made in tests.

The test suite drives the real aiogram dispatcher through an in-memory emulation of the Telegram Bot API
(`tests/fake_telegram.py`). It covers onboarding, reminder buttons, the calendar, shared lists, data isolation,
DST and month-end edge cases, worker restarts, duplicate protection, flood control and rate limiting.

## License

All rights reserved (portfolio project).
