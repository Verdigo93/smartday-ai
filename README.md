<p align="center">
  <img src="docs/assets/wordmark.svg" alt="SmartDay AI — Your life. Organized smarter." width="560">
</p>

<p align="center">
  A Telegram assistant for tasks, reminders, shopping lists and notes.<br>
  Write in plain language, in the chat or in its built-in Mini App, and it puts every message in the right place.
</p>

<p align="center">
  <img src="docs/assets/showcase.png" alt="SmartDay AI Mini App: Today, Tasks, Calendar (dark), Stats (dark), Shopping list" width="100%">
</p>

> **Portfolio project.** The source is public so you can review it. The bot is shown on video rather than kept
> running on a server. What has and has not been tested is listed in [docs/TESTING.md](docs/TESTING.md) and
> [PROGRESS.md](PROGRESS.md). 🇺🇦 [Українською](docs/uk/README.md)

## At a glance

| | |
|---|---|
| **Natural language** | “Remind me tomorrow at 10 to call my client” → a reminder at 10:00. Ukrainian, English, Russian. Works offline with a built-in parser and gets smarter with Claude or OpenAI. |
| **Voice notes** | Speech-to-text, then the bot shows what it understood and acts only after you confirm. |
| **Reliable reminders** | Recurring rules (RFC 5545), time zones and daylight-saving changes, quiet hours, snooze buttons. Reminders survive restarts and are never sent twice by parallel workers. |
| **Mini App** | A React app inside Telegram: today's plan, tasks, calendar, weekly stats, shared lists. Uses the user's Telegram theme (light/dark) and Telegram's signed sign-in. |
| **Privacy by design** | Every database query is bound to the signed-in user. Logs never contain message text. The admin panel shows only anonymous totals. Users can export (JSON / CSV / iCalendar) or delete all their data. |
| **Production habits** | PostgreSQL, Alembic migrations, Docker Compose, 236 Python + 13 frontend tests, 87 % branch coverage. A load test with 300 simultaneous users found a bottleneck, it was fixed, and the rerun had 0 errors. |

**Docs:** [Deployment guide](docs/DEPLOYMENT.md) · [Testing & performance](docs/TESTING.md) · [Case study](docs/CASE_STUDY.md) ·
[Brand & logo](docs/BRAND.md) · [Progress log](PROGRESS.md)

## Screenshots

| Today | Tasks | Calendar | Stats | Shared list |
|---|---|---|---|---|
| <img src="docs/screenshots/light_today.png" width="160"> | <img src="docs/screenshots/light_tasks.png" width="160"> | <img src="docs/screenshots/light_calendar.png" width="160"> | <img src="docs/screenshots/light_stats.png" width="160"> | <img src="docs/screenshots/light_lists.png" width="160"> |
| <img src="docs/screenshots/dark_today.png" width="160"> | <img src="docs/screenshots/dark_tasks.png" width="160"> | <img src="docs/screenshots/dark_calendar.png" width="160"> | <img src="docs/screenshots/dark_stats.png" width="160"> | <img src="docs/screenshots/dark_lists.png" width="160"> |

The screenshots are real renders of `webapp/` on the bot's built-in demo data (`/demo`) at phone size, with the
default Telegram light and dark themes.

## Features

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
- **Interface**: Ukrainian, English and Russian. An inline calendar and time picker help you set dates. Buttons edit the current message instead of sending new ones, so the chat stays clean.

## AI assistant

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
configurable too. Without a key the bot runs in **basic mode** with the built-in offline parser.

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
until the next day. The default model is `claude-haiku-5-5`: $0.10 / $0.50 per 1M input/output tokens
(prompts up to 100K tokens). `claude-opus-5-5` costs $4 / $20 (Anthropic list prices, 2026-11).

**Voice messages.** Set `VOICE_PROVIDER=openai` to transcribe voice notes with the OpenAI
transcription API (`gpt-transcribe` by default). Telegram's OGG/Opus format is accepted as is.
The bot always shows the recognised text first. It acts only after **✅ Do it**, and **📝 Note** saves the text as a note.

*Local alternative (not bundled):* [faster-whisper](https://github.com/SYSTRAN/faster-whisper) runs on
your own server with no per-minute fees and needs no system ffmpeg. The project publishes this benchmark:
the `small` model in `int8` on an 8-thread i7-12700K transcribed 13 minutes of audio in 1 min 42 s
and used about 1.5 GB of RAM. By that ratio a 30-second voice note would take a few seconds on a similar CPU.
This is an estimate and has not been measured here. Choose it if privacy matters more than an extra
~1.5–2 GB of RAM and a larger Docker image.

## Digests, statistics and your data

- **Morning plan** (default 08:00): today's tasks, overdue tasks and today's reminders.
- **Evening summary** (default 21:00): what got done, what is left, how much is planned for tomorrow.
- **Weekly report** on Sunday at the evening time: created vs completed, completion of planned tasks,
  streak of productive days, a per-day chart, top categories and the trend against the previous week.
- `/stats` shows the same weekly statistics on demand, with ◀️ ▶️ navigation through past weeks.
- Digest times are set in ⚙️ Settings → 🌅 Digests. A digest with no content is not sent.
  Quiet hours postpone a digest to the end of the quiet period. Users inactive for 14+ days get no digests.
- `/export` (⚙️ Settings → 📦 My data) sends a copy of the user's own data as **JSON**, **CSV** (zip of 4 tables,
  opens in Excel / Google Sheets) or **iCalendar `.ics`** (dated tasks and reminders, recurring ones keep their rule).
- **Delete all my data**: the bot shows exactly what will be deleted, asks for confirmation and then erases the account.

## Admin panel

`/admin` works only for Telegram ids listed in `ADMIN_IDS`; for everyone else the command does not exist.
It shows **aggregated, anonymous figures only**: there is no screen that opens a user's tasks, notes or messages.

| Screen | Shows |
|---|---|
| 📈 Overview | users total, active in 24 h / 7 days, new users, blocked the bot; number of tasks, reminders, notes, lists |
| 🧩 Features | daily counters for today / 7 days: tasks, reminders, notes, list items, AI requests, AI fallbacks, voice, reminders and digests sent, exports, deletions |
| 🩺 System | database ping, AI and voice provider status (key present or not), worker heartbeat, reminder queue (overdue, oldest delay, next hour, paused), digests due |
| 🐞 Errors | last 24 h grouped by error class and place (`command:stats`, `button:t`, `reminder:process`) — never the message text |

## Demo mode

For a public demo bot set `DEMO_MODE=true`:
- `/demo` fills the account with a realistic sample week in the user's language (tasks — some already done — reminders, notes, a shopping list);
- stricter limits apply automatically: `DEMO_AI_DAILY_LIMIT` (default 10 AI requests a day), `DEMO_MAX_RECORDS` (default 50 per type), 5 lists, 30 s voice;
- every demo account is erased `DEMO_TTL_HOURS` (default 24) after it was created; `/start` begins again;
- `/start` and `/help` show a banner explaining this.

## Mini App

A web app that opens inside Telegram (button **📱** next to the message field, or `/app`).
It works with the same data as the chat: a task added in the app is visible in the bot and vice versa.

| Screen | What it does |
|---|---|
| Today | progress ring, overdue tasks, today's plan, upcoming reminders, week chart, streak |
| Tasks | Active / Today / Done; tap to edit (title, category, priority, date, time, reminder), tick to complete |
| Calendar | month grid with dots for tasks, completed tasks and reminders (including recurring ones); day details; add a task to a day |
| Stats | completed / created / planned, trend vs last week, per-day bars, categories, browse previous weeks |
| Lists | lists you own or share; add several items at once ("milk, bread, eggs"), tick, delete, remove checked |

- **Telegram look:** colours come from the user's Telegram theme (light and dark, updated live), native back button,
  haptic feedback, safe areas on phones with a notch, animations respect "reduce motion".
- **Languages:** Ukrainian, English, Russian (the user's bot language).
- **Sign-in without passwords:** Telegram signs the user data (`initData`); every API request sends it as
  `Authorization: tma <initData>` and the server checks the HMAC-SHA256 signature with the bot token
  ([official algorithm](https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app)),
  rejects expired (`WEBAPP_AUTH_MAX_AGE`) or altered data, and takes the user id **only** from the signed data.
  Every query is bound to that id, so a user cannot open someone else's tasks or lists (tested).
- **API:** FastAPI (`smartday/api/`), the same services as the bot (limits, validation, undo rules), per-user rate limit,
  no request bodies or URLs in logs, `Cache-Control: no-store`, errors without echoing user input.
- **Frontend:** React 19 + TypeScript + Vite (`webapp/`), hand-made SVG charts, no UI or chart libraries (≈81 KB gzip).

Telegram opens Mini Apps only over **HTTPS**: set `WEBAPP_URL` to the public address of the `api` service
(a tunnel for testing, a domain with a certificate in production). Without `WEBAPP_URL` the bot simply has no app button.

**Local development without Telegram:**

```bash
python -m smartday.api                         # API + built app on http://localhost:8080
cd webapp && npm install && npm run dev        # or: live-reload frontend on :5173 (proxies /api)
python -m smartday.api.devlink --user 111 --seed [--dark] [--url http://localhost:5173/]
```

`devlink` prints a link signed with your `BOT_TOKEN`, exactly like Telegram does, so the real signature check runs.

## Architecture

```
Telegram chat ──► bot (aiogram 3) ──┐
                                    ├──► services ──► repositories ──► PostgreSQL
Mini App (React) ──► api (FastAPI) ─┘                                      │
                                    worker (reminders, digests, cleanup) ◄─┘
```

| Layer | Path | Responsibility |
|---|---|---|
| Handlers | `smartday/bot/handlers/` | Telegram I/O only |
| Mini App API | `smartday/api/` | initData signature check, JSON endpoints, serves `webapp/dist` |
| Mini App UI | `webapp/src/` | React screens, Telegram theme and native controls |
| Views / keyboards | `smartday/bot/views.py`, `keyboards.py` | Screens, inline calendar |
| Services | `smartday/services/` | Business rules, validation, undo |
| Repositories | `smartday/repositories/` | Every query is bound to the current user id |
| AI | `smartday/ai/` | Providers, strict action schema, prompt, daily quota, speech-to-text |
| Parsing | `smartday/parsing/` | Date parser (UA/EN), RFC 5545 recurrence, DST-safe conversion |
| Reports | `smartday/bot/reports.py` | Digest and statistics rendering |
| Worker | `smartday/worker/` | Reminders, digests, demo cleanup, heartbeat for the admin panel |

**Reliable reminders.** The worker polls the database every 20 seconds. It claims due rows with
`SELECT … FOR UPDATE SKIP LOCKED` plus a short lease, delivers them, then advances recurring rules.
- Nothing is lost on restart, because all schedule state lives in PostgreSQL.
- Two workers never send the same reminder.
- A failed send is retried after the lease expires. If a reminder fails 5 times it is paused.
- Sending respects Telegram's broadcast limits: at most ~25 messages/s overall and 1 message/s per chat. The worker honours `RetryAfter` (HTTP 429).

**Digests are sent at most once.** The worker moves `next_*_at` to the next occurrence in the same transaction
that claims the user (`FOR UPDATE SKIP LOCKED`), before sending. A crash can lose one digest but never duplicates it.
Reminders use the opposite policy (at least once), because a lost reminder is worse than a repeated one.

**Privacy.** Logs contain ids and error types only, never the text of messages, tasks or notes.
Usage metrics are daily counters without user ids; the error log stores the error class and place only.

**Built for bursts.** The transaction is committed before every Telegram API call, so a slow network never
holds a database connection; the worker sends up to 8 messages in parallel under the rate limiter.
With 300 users writing at the same moment: 0 errors, ~90 messages/s on SQLite ([details](docs/TESTING.md)).

**No Redis is needed.** Dialog state (FSM) is stored in PostgreSQL in the same transaction as the data change.

## Tech stack

Python 3.12 · aiogram 3.34 (Bot API 10.5) · SQLAlchemy 2.1 (async) · Alembic · PostgreSQL 17 ·
python-dateutil (RRULE) · pydantic-settings · Anthropic / OpenAI SDKs (optional) · FastAPI + uvicorn ·
React 19 + TypeScript + Vite · Docker Compose · pytest · vitest

## Quick start (Docker)

Step-by-step for a server or your own PC: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

```bash
cp .env.example .env        # set BOT_TOKEN and POSTGRES_PASSWORD
docker compose up -d --build
docker compose logs -f bot worker api
```

`migrate` applies database migrations before `bot`, `worker` and `api` start.
The Docker image builds the Mini App itself (Node is only needed inside the build).

## Development

```bash
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest --cov                                     # SQLite, no network needed
TEST_DATABASE_URL=postgresql+asyncpg://smartday:<password>@localhost:5432/smartday_test pytest
cd webapp && npm install && npm test && npm run build   # Mini App: unit tests, type check, build
```

Coverage and load test: see [docs/TESTING.md](docs/TESTING.md) (`python -m loadtest.run --users 300`).

AI tests use fake providers and stub SDK clients, so **no API calls and no costs** are made in tests.

The test suite drives the real aiogram dispatcher through an in-memory emulation of the Telegram Bot API
(`tests/fake_telegram.py`). It covers onboarding, reminder buttons, the calendar, shared lists, data isolation,
DST and month-end edge cases, worker restarts, duplicate protection, flood control and rate limiting.

## Author and license

Built by **Anatolii (Verdigo93)** with AI pair-programming. Code © 2026, all rights reserved: you may read and
evaluate it, but reuse needs written permission. Available for similar projects on Upwork.
