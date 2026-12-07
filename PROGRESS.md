# SmartDay AI — progress log

## Stages

| # | Stage | Status |
|---|---|---|
| 1 | Core version: tasks, reminders, lists, notes, menu, calendar, time zones, UA/EN, date parser, Docker | ✅ Code + automated tests done · ⏳ Telegram & PostgreSQL checks pending (need Docker + token) |
| 2 | AI (Claude/OpenAI via env), voice (Whisper) | not started |
| 3 | Morning/evening digests, weekly stats, admin panel, export (JSON/CSV/ICS), delete-all, demo mode | not started |
| 4 | Telegram Mini App | not started |
| 5 | Testing & optimisation | not started |
| 6 | Deployment & portfolio materials | not started |

## Stage 1 — 2026-12-07

### Done
- Project layout: handlers / views / services / repositories / parsing / worker (see README).
- Models + first Alembic migration (`migrations/versions/0001_initial_schema.py`).
- Offline UA/EN date parser that handles relative times, dates, weekdays, parts of day, am/pm and recurrence.
  Hours 1–7 with no qualifier are treated as ambiguous, and the bot asks which one is meant.
- RRULE recurrence evaluated in local wall-clock time:
  - the 29th–31st clamp to the month's last day; Feb 29 falls on Feb 28 in non-leap years;
  - local time is kept across DST changes;
  - occurrences missed during downtime are skipped, and only one catch-up reminder is sent.
- Tasks: categories, priorities, due date (with or without a time), a card with actions, list of completed tasks.
- Reminders: Done / +15 min / +1 h / Tomorrow. Snoozing a recurring reminder creates a one-off copy and leaves the series intact.
- Lists:
  - default "Shopping" list, multiple lists, tap to check an item, clear checked items;
  - invite link (owner only, can be revoked), member notifications, leave list, delete list (owner only).
- Notes. Forwarded messages can become a task, reminder, note or list item.
- "My day" with a progress bar. Quiet hours. Time zones by preset, IANA name or UTC offset.
- `/undo`: an inverse-operation log; ownership is re-checked when it runs; 60-minute window.
- Onboarding: language → time zone → tour. Persistent reply-keyboard menu. Inline calendar and time picker.
- DB-backed FSM storage that shares the handler's transaction (no Redis).
- Middlewares:
  - per-user rate limit;
  - friendly error replies (never a crash);
  - one DB session per update;
  - paused reminders resume when a user who blocked the bot returns.
- Worker:
  - lease plus `FOR UPDATE SKIP LOCKED` claiming, so restarts are safe and reminders are not duplicated;
  - quiet-hours postponement;
  - Telegram limits (25/s overall, 1/s per chat) and `RetryAfter` handling;
  - network retries with back-off; the user is marked blocked on 403; a reminder is paused after 5 failures.
- Docker: `Dockerfile`, `docker-compose.yml` (db → migrate → bot + worker), test DB init script.
- Docs: README (EN) and `docs/SETUP_UK.md` (setup steps plus a manual test checklist, in Ukrainian).

### Verified (how)
- `pytest`: **117 passed** on SQLite. Total coverage 77%:

  | Area | Coverage |
  |---|---|
  | parser | 92% |
  | recurrence | 92% |
  | worker | 85–91% |
  | middlewares | 94% |
  | services | 68–92% |
  | handlers | 39–68% |

  Run: `pytest --cov`.
- Bot flows run through the real aiogram Dispatcher against an emulated Bot API (`tests/fake_telegram.py`):
  - onboarding, manual time zone, language switch;
  - quick add, reminders created with a "remind me" prefix, forwarded messages;
  - ambiguous hour, a time in the past;
  - reminder buttons, task card actions with undo, calendar;
  - shared list with notifications;
  - forged callback ids from another user (all refused);
  - unknown commands, malformed callbacks;
  - rate limit, 20 parallel users, every menu section in both languages.
- Worker tests:
  - a reminder is sent once and not resent after a restart;
  - a crash after claiming is recovered once the lease expires;
  - two workers running at the same time produce no duplicates;
  - recurring reminders advance; a long downtime gives a single catch-up;
  - quiet hours postpone delivery; a user who blocked the bot gets their reminders paused;
  - RetryAfter and network errors are retried; persistent failures pause the reminder;
  - a reminder deleted mid-flight is not sent;
  - rate limiter spacing.
- Alembic: `upgrade head` → `check` (no drift between models and the migration) → `downgrade base`, on SQLite.
- `ruff check` (pyflakes, bugbear, pyupgrade, simplify): clean.

### NOT verified yet (honest list)
- **PostgreSQL**: Docker was not installed on the development machine. The suite has only run on SQLite.
  `SKIP LOCKED` row locking only really applies on PostgreSQL. To verify, run the suite with `TEST_DATABASE_URL`
  (see `docs/SETUP_UK.md`, step 5).
- **Real Telegram**: no bot token was available. Rendering of the coloured buttons (Bot API 9.4 `style`) and of
  the persistent menu has not been seen in a real client. To verify, follow the manual checklist in `docs/SETUP_UK.md`, step 6.
- **docker compose build/up** has not been run (no Docker).

### Known limitations / decisions
- Delivery is "at least once": if the worker dies between a successful send and the DB update, that single
  reminder can arrive twice. This is chosen over the risk of losing a reminder.
- A time that falls in a DST gap (e.g. 03:30 on the spring-forward night) fires at 04:30 that day.
- The list item splitter treats "і / and / та" as separators ("хліб і масло" → 2 items).
- Categories are a fixed set (work, personal, home, health, study, shopping, other).
- On Windows, a very long project path breaks `pip` inside a venv. The dev venv lives in a short path for that reason.

### Next steps
1. User: install Docker Desktop, create the bot in @BotFather, fill `.env`, `docker compose up -d --build`.
2. Run the test suite against PostgreSQL and go through the manual Telegram checklist.
3. Stage 2: AI layer (provider abstraction for Claude/OpenAI, strict schema validation, daily AI quota,
   prompt-injection-safe action execution) and voice messages.
