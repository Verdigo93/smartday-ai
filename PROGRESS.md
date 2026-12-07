# SmartDay AI — progress log

## Stages

| # | Stage | Status |
|---|---|---|
| 1 | Core version: tasks, reminders, lists, notes, menu, calendar, time zones, UA/EN, date parser, Docker | ✅ Code + automated tests done · ⏳ Telegram & PostgreSQL checks pending (need Docker + token) |
| 2 | AI (Claude/OpenAI via env), voice messages | ✅ Code + automated tests (fake providers) · ⏳ real API calls not made (no keys) |
| 3 | Digests, weekly stats, export (JSON/CSV/ICS), delete-all, admin panel, demo mode, Russian language | ✅ Code + automated tests · ⏳ Telegram/PostgreSQL checks pending |
| 4 | Telegram Mini App: dashboard, tasks, calendar, stats, lists; initData auth; Telegram themes | ✅ Code + automated tests + browser check · ⏳ check inside real Telegram pending (needs HTTPS tunnel) |
| 5 | Testing & optimisation: coverage report, load test (300 users), 4 performance fixes | ✅ Done on SQLite · ⏳ load test on PostgreSQL pending (needs Docker) |
| 6 | Deployment guide & portfolio materials | ✅ Done (docs, logo, screenshots) · ⏳ demo video to be recorded by the author; publishing to GitHub needs the author's go-ahead |

## Stage 6 — 2026-12-07

Portfolio materials and the deployment guide. By agreement there is no paid server: the bot is demonstrated on
video, recorded on the author's PC, and the code is published on GitHub (with the author's approval).

### Done
- **README** reworked as a showcase: wordmark, a 5-screen showcase image, "at a glance", light/dark screenshot
  table, links to all docs. Stage labels removed from headings; the license section names the author.
- **Logo and brand** (`docs/BRAND.md`):
  - `docs/assets/logo.svg`: a sunrise whose sun is a check mark;
  - `docs/assets/wordmark.svg`: follows the viewer's dark mode;
  - `docs/assets/avatar-640.png`: the bot's profile picture;
  - colours and typography.
- **Screenshots** (`docs/screenshots/`, 10 files, `docs/assets/showcase.png`):
  - real renders of the Mini App on the built-in demo data at 390×844 @2x, with Telegram's default light and dark
    themes;
  - made with headless Edge through the DevTools protocol.
  - The script lives outside the repo; it is a one-off tool.
- **Deployment guide** (`docs/DEPLOYMENT.md`):
  - A: own PC with a tunnel; B: an Ubuntu VPS with Caddy HTTPS;
  - backups and restore, updates, monitoring, scaling rules (one polling bot, many workers), a security checklist.
- **Case study** (`docs/CASE_STUDY.md`): problem, solution, engineering decisions, measured results, honest limits.
- **Upwork kit** (`docs/portfolio/UPWORK.md`):
  - the portfolio entry fields;
  - three cover-letter templates (reminders, AI bot, Mini App);
  - rules against claiming experience that isn't real.
- **Demo video script** (`docs/portfolio/VIDEO_SCRIPT.md`):
  - 10 scenes, ~85 s, with captions and an optional voice-over;
  - a 30 s vertical cut;
  - a privacy checklist before publishing.
- **Ukrainian versions:** `docs/uk/README.md`, `CASE_STUDY.md`, `VIDEO_SCRIPT.md`, `UPWORK.md` (how to use the kit).
- **Mini App fix found while taking screenshots:**
  - The tab bar was 86 % opaque. Where `backdrop-filter` blur is unavailable, the text underneath showed through.
  - It is now fully opaque (`webapp/src/styles.css`).
- `docs/SETUP_UK.md` step 1: Windows needs Docker Desktop's **All-users** installation (found by the author:
  per-user mode cannot turn on "Virtual Machine Platform").

### Checks
- All relative links and anchors in README, PROGRESS and `docs/**` resolve (script check, 0 problems).
- `vitest` 13 passed; Mini App rebuilt. Python code is unchanged since the last commit (236 passed).

### Not done / open decisions
- The demo video has to be recorded by the author once the bot runs on his PC (needs Docker, a token, an API key
  and a tunnel). After that, add the YouTube link to README, CASE_STUDY and the Upwork entry.
- GitHub publication: approved by the author on 2026-12-08, the whole repository including `docs/portfolio/`.
- The deployment guide has not been run on a real VPS.

## Stage 5 — 2026-12-07

### Done
- **Load test** `loadtest/run.py` (`python -m loadtest.run --users 300`): production code, 300 simultaneous users with
  realistic data, emulated Telegram API with 80 ms latency. Scenarios: bot (2 400 messages at once), Mini App API
  (2 400 requests), 300 reminders due in the same minute, 300 morning digests. Works on SQLite or a throwaway
  PostgreSQL database (`--db-url`, refuses names without "test"/"load" because it wipes the database).
- **Performance fixes found by it:**
  1. `CommitBeforeSend` request middleware: commit before every Telegram API call, so handlers never hold a DB
     connection during network waits (bot: pool exhaustion + 207 errors → 0 errors, 9 → 92 msg/s).
  2. FSM storage caches absent records per update; aiogram's FSM middleware moved inside our DB session
     (3–4 dialog-state reads per message → 1).
  3. `last_active_at` written at most every 5 minutes instead of on every message / API request.
  4. Worker sends reminders and digests with bounded concurrency (`WORKER_SEND_CONCURRENCY=8`) under the shared
     rate limiter; HTTP 429 pauses all senders (8 → 25 msg/s, i.e. Telegram's limit).
- **Coverage report** `docs/TESTING.md`; new tests for the inline date picker (all paths, stale buttons, past
  times, typed times), notes, and the four performance guarantees. Chat calendar 42 % → 93 %, notes 63 % → 100 %.

### Verified (how)
- `pytest`: **235 passed** (12 new: `test_stage5.py`, `test_chat_flows.py`). Coverage **89.5 % lines, 87.0 % lines +
  branches**. `ruff` clean. `vitest` 13 passed.
- Load test, 300 users, SQLite: all 4 scenarios 0 errors (table in `docs/TESTING.md`). Before/after comparison
  run on the original code (stashed) and the optimised code.

### NOT verified yet (honest list)
- Load test on PostgreSQL (no Docker here): expected faster than SQLite (20 connections instead of 1), not measured.
- Real Telegram latency and limits under load.

### Known limitations / decisions
- Committing before a Telegram call means a handler that fails *after* sending keeps the changes made before the
  send (the user has already been told they were saved). This is the intended order.
- Frontend coverage is not measured (would need a new package, `@vitest/coverage-v8`); 13 unit tests cover the logic.

### Next steps
1. Stage 6: portfolio materials (README showcase, Upwork case, cover letter, video script, logo concept, deployment guide).

## Stage 4 — 2026-12-07

### Done
- **API** (`smartday/api/`, FastAPI): `/api/me`, `/dashboard`, `/tasks` (list/create/edit/delete),
  `/calendar?month=`, `/day?date=`, `/stats?offset=`, `/lists` (+ items, toggle, clear checked). Reuses the bot's
  services, so limits, validation and per-user isolation are the same as in the chat.
- **Authorization** (`smartday/api/auth.py`): Telegram `initData` HMAC-SHA256 check (official algorithm, constant-time
  compare), duplicate keys rejected, max length, `auth_date` not older than `WEBAPP_AUTH_MAX_AGE` and not in the future,
  bots and invalid ids rejected. User id comes only from the signed data. First visit creates the user (language from Telegram).
- **Protection:** per-user rate limit (`API_RATE_LIMIT_PER_MINUTE`), `nosniff` / `no-referrer` / `no-store` headers,
  validation errors never echo the input, no access log (URLs contain dates), localized error messages.
- **Mini App UI** (`webapp/`, React 19 + TypeScript + Vite 8): Today dashboard (progress ring, overdue, plan, reminders,
  week bars, streak), Tasks (3 filters, editor sheet with category / priority / quick dates / time / reminder),
  Calendar (month grid with task / done / reminder dots incl. recurring reminders, day view, add to day),
  Stats (KPIs, trend, per-day bars, categories, previous weeks), Lists (progress, add several items, toggle with
  optimistic update, delete, remove checked). UA / EN / RU.
- **Telegram integration:** theme colours from `--tg-theme-*` (light/dark, live `themeChanged`), header/background colour,
  native BackButton for sheets and list view, haptics, native confirm dialogs, safe-area insets, vertical swipes disabled
  (Bot API 7.7+), `prefers-reduced-motion`.
- **Bot:** `/app` command with a `web_app` button, chat menu button "SmartDay" opens the app (`setChatMenuButton`),
  `/app` in the command menu — all only when `WEBAPP_URL` is set; `WEBAPP_URL` must be `https://`.
- **Docker:** multi-stage image (Node builds `webapp/dist`, Python serves it), new `api` service on `127.0.0.1:8080`.
- **Dev helper** `python -m smartday.api.devlink`: prints a link signed with `BOT_TOKEN` (like Telegram does),
  `--seed` fills demo data, `--dark` uses Telegram's dark theme. No auth bypass exists in the server.

### Verified (how)
- `pytest`: **223 passed** (17 new in `tests/test_api.py`): signature genuine / tampered / other bot / expired / future /
  unknown fields; 401 without or with bad auth; user creation; rate limit 429; task lifecycle; clean 422s;
  409 on limits; **user A gets 404 for user B's tasks, lists and items**; shared list member rights; calendar with
  recurring reminders, day, dashboard, stats; `/app` with and without `WEBAPP_URL`; menu button + command menu;
  https-only `WEBAPP_URL`; devlink link passes the real signature check. Coverage 88%. `ruff`: clean.
- `vitest`: **13 passed** — i18n key parity and placeholders in 3 languages, Monday-first month grid, leap years,
  month/year borders, API client sends `tma` header and handles errors / 204.
- `tsc --noEmit` (strict) and `vite build`: OK, bundle 81 KB gzip.
- **Browser check** (in-app browser, 375×812 phone size, real API on SQLite with demo data, signed link):
  all 5 screens in Telegram light and dark themes; created a task with date, time and reminder; completed it;
  opened a list; without a signature the page shows "Open it in Telegram" and the API returns 401.
  Found and fixed: month name capitalised in the date ("7 Грудня").

### NOT verified yet (honest list)
- Inside the real Telegram app (iOS / Android / Desktop): needs an HTTPS address (tunnel or server) — checks 34–43.
  Haptics, native BackButton, confirm dialogs, safe areas and live theme switching are only active there.
- `docker compose build` with the new Node stage (Docker is not available here).
- API against PostgreSQL (tests ran on SQLite; the same suite supports `TEST_DATABASE_URL`).

### Known limitations / decisions
- Notes and reminder creation stay in the chat (as agreed); reminders are read-only in the app.
- Rate limiting is in memory (one `api` process). Several replicas would need a shared store.
- Telegram's script caches the theme per browser tab — only matters for the local devlink test.

### Next steps
1. User: tunnel + manual checks 34–43 from `docs/SETUP_UK.md`.
2. Stage 5: testing and optimisation.

## Stage 3 — 2026-12-07

### Done
- **Russian language** (user request): full interface (`smartday/i18n/ru.py`, same keys as uk/en), bot commands,
  language auto-detection (ru/be/kk → Russian), the offline date parser (Russian words are mapped onto the
  Ukrainian grammar, titles keep the original words) and AI prompts. Interface languages: **3** (UA, EN, RU).
- **Digests** (`services/digests.py`, `worker/digests.py`, `bot/reports.py`): morning plan, evening summary,
  weekly report on Sunday. Per-user local times, set in ⚙️ → 🌅 Digests; quiet hours postpone them;
  empty digests and inactive (14+ days), blocked or not-onboarded users are skipped; a digest over 3 h late is skipped.
  At most once: `next_*_at` moves forward in the claiming transaction before sending. Time-zone change reschedules.
- **Statistics** (`services/stats.py`): created / completed / completion of planned tasks, per-day chart, top categories,
  streak, overdue now, notes, trend vs previous week. `/stats` + week navigation; the weekly digest uses the same numbers.
- **Export** (`services/account.py`): JSON, CSV zip (4 tables, UTF-8 BOM for Excel, spreadsheet formula injection neutralised),
  iCalendar `.ics` (RFC 5545 escaping and 75-octet line folding, TZID times, RRULE for recurring reminders, alarms).
- **Delete all my data**: shows counts (and a warning about shared lists), asks for confirmation, deletes the user row
  (DB cascade), unlinks the author from items in other people's lists, removes FSM state. Committed immediately.
- **Admin panel** `/admin` (`handlers/admin.py`, `services/admin.py`): Overview, Features, System, Errors.
  Only `ADMIN_IDS`; non-admins get no admin response. Aggregated anonymous data only.
- **Monitoring**: daily usage counters (`metrics` table, upsert, no user ids); error log (`error_events`: class + place only,
  capped at ~1000 rows) filled by the bot middleware and the worker; worker heartbeat (`heartbeats`).
- **Demo mode** (`services/demo.py`): `DEMO_MODE=true` caps limits (AI 10/day, 50 records, 5 lists, 30 s voice),
  `/demo` seeds a localized sample week (replaces data after confirmation), worker erases accounts older than
  `DEMO_TTL_HOURS` (checked every 10 min), banner in /start and /help, `/demo` in the command menu.
- **Worker** now runs reminders + digests + demo cleanup + heartbeat in one loop (`worker/runner.py`).
- Migration `0003_digests_metrics.py`: new user columns (existing users get 08:00 / 21:00 / weekly on), 3 new tables.
- Fixed a stage 1 parser bug: «кожен понеділок», «кожен місяць» were not recognised as recurring.

### Verified (how)
- `pytest`: **206 passed** (was 169). New: `tests/test_stage3.py` (22 tests) and Russian cases in `tests/test_parser.py`.
  - Digest schedule: daily/weekly/off, strictly-after rule, **DST** (08:00 stays 08:00 across 29 March), time-zone change.
  - Digest worker: content of morning/evening/weekly messages, sent once (no duplicate on next tick), quiet hours postpone,
    inactive user skipped, late digest skipped, turned off after scheduling, blocked user, empty digest not sent.
  - Statistics: exact numbers for a constructed week (created 5, completed 3, planned 3/1, per-day, streak 3, trend ↑2),
    navigation buttons.
  - Export: JSON content and isolation from another user; CSV zip names, BOM, formula neutralised, multiline notes;
    ICS line length ≤ 75 octets, CRLF, escaping, all-day/timed/RRULE/VALARM, done tasks excluded.
  - Delete: only the user's data is removed; other user's list and FSM state survive; `added_by` unlinked; metric counted.
  - Bot flows through the real dispatcher: `/stats`, digest settings (invalid time ignored), three exports as documents,
    delete with confirmation, `/start` after deletion; `/admin` refused for a non-admin, four screens for the admin,
    no task text on any admin screen; worker heartbeat → "worker ok" and stale after 10 min.
  - Error middleware stores class + place only (the message text is not stored); user still gets a friendly reply.
  - Demo: limits capped, `/demo` off when disabled, seed in uk/en/ru, replace without duplicates, banner, TTL purge
    (only old accounts, throttled, never when demo mode is off).
  - Migration: `alembic upgrade head` → `alembic check` (models match) → `downgrade base` on SQLite.
- Two real bugs were found by these tests and fixed: a time like `07:00` cannot be in callback data (`:` is the separator),
  and `expire_all()` in demo seeding broke async loading.
- Coverage: 87 % overall; new services 95–100 %.
- `ruff check`: clean.

### NOT verified yet (honest list)
- Nothing from stage 3 was tried in a **real Telegram client** or on **PostgreSQL** yet (no Docker/token on this machine).
  The PostgreSQL branch of the metrics upsert (`ON CONFLICT DO UPDATE`) and `FOR UPDATE SKIP LOCKED` for digests run only on PostgreSQL.
  To verify: `docs/SETUP_UK.md` step 5 (tests on PostgreSQL) and checks 25–33.
- The `.ics` file was checked against RFC 5545 rules in tests but **not imported** into Google/Apple Calendar yet (check 29).
- Russian texts were written by me, not proof-read by a native speaker.

### Known limitations / decisions
- Digest times are chosen from preset buttons (06–10 and 18–22). Free time input can be added later if needed.
- The weekly report reuses the evening time (19:00 if the evening summary is off).
- Statistics show at most 12 weeks back. "Reminders sent" is a global counter only, not per user (by design, no per-user tracking).
- The ICS uses `TZID=<IANA name>` without a `VTIMEZONE` block. Google, Apple and Outlook resolve IANA names; strict validators may warn.
- Deleting an account deletes lists the user owns for all members (they are warned in the confirmation).
- Demo cleanup erases the whole account (not only the sample data) after the TTL — that is what a public demo needs.
- The admin panel shows the error class and place, not stack traces; stack traces are in the container logs.

### Next steps
1. User: run the manual checks 25–33 (and the still pending checks 1–24) after `docker compose up -d --build`.
2. Stage 4: Telegram Mini App.

## Stage 2 — 2026-12-07

### Done
- `smartday/ai/`:
  - `schema.py`: the strict action plan. Up to 3 actions, 13 whitelisted intents. A JSON Schema is sent to the provider,
    and Pydantic re-validates the result (formats, lengths, ranges, required fields per intent, repeat consistency).
  - `prompt.py`: a static system prompt that the provider can cache. The user turn carries local date/time, time zone and
    interface language. User text is wrapped in tags, `<`/`>` are neutralised and the length is capped at 1500 characters.
  - `providers.py`:
    - `ClaudeProvider`: Anthropic SDK 2.17, structured outputs via `output_config.format` with effort `low`.
      For models that support it, the server-side refusal fallback is on (`fallbacks="default"`).
    - `OpenAIProvider`: Responses API with a `json_schema` strict format and `store=false`.
    - Errors and refusals, truncated output and invalid JSON all raise `AIError`, and the bot then uses the offline parser.
  - `quota.py`: a per-user, per-local-day request counter (table `ai_usage`, migration `0002_ai_usage.py`).
    The "limit reached" notice is shown once a day.
  - `speech.py`: OpenAI transcription (`gpt-transcribe` by default). OGG/Opus is sent as is.
- `smartday/bot/assistant.py`: executes a plan through the existing user-scoped services.
  - Complete or delete: searches only the current user's items by keyword stems and shows a card or a choice of up to 5. Nothing changes without a tap.
  - Clarifying questions keep the original request for 15 minutes and use it once.
  - Lists: finds the named list by fuzzy match or creates it; "shopping" synonyms map to the default list.
- Voice handler:
  - checks duration and size, counts against the quota, downloads and transcribes;
  - shows the recognised text with **Do it / Note / Cancel**.
- Settings: `AI_PROVIDER`, `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CLAUDE_EFFORT`, `OPENAI_API_KEY`, `OPENAI_MODEL`,
  `AI_TIMEOUT_SECONDS`, `AI_DAILY_LIMIT`, `VOICE_PROVIDER`, `VOICE_MODEL`, `VOICE_MAX_SECONDS`. Keys are `SecretStr`.
- Coverage config: added `concurrency = ["greenlet", "thread"]`. Before this, coverage lost track inside SQLAlchemy
  greenlets, so the stage 1 coverage numbers for handlers were under-reported.

### Verified (how)
- `pytest`: **168 passed** (117 from stage 1 + 51 new in `tests/test_ai.py`), total coverage **85%**.

  | Module | Coverage |
  |---|---|
  | ai/schema | 98% |
  | ai/quota, ai/prompt | 100% |
  | ai/providers | 87% |
  | bot/assistant | 88% |

- Schema: the 5 prompt examples (the spec's examples) parse. 19 kinds of bad output are rejected (unknown intent,
  extra field such as `user_id`, impossible date, bad time, too many actions, missing fields, inconsistent repeat…).
  The JSON Schema obeys the strict-mode rules (all keys required, `additionalProperties: false`, no numeric/length keywords).
- Provider adapters were tested against stub SDK clients:
  - Claude: request shape (`output_config.format`, effort, fallbacks only for supported models) and error mapping
    (refusal, max_tokens, empty, invalid JSON, connection error, 429).
  - OpenAI: strict format, `store=false`, refusal and incomplete responses.
  - Transcriber: request shape and error mapping.
- Bot flows through the real aiogram dispatcher with a fake provider:
  - all 5 spec examples;
  - shared list and named lists;
  - weekly every-other-week rule;
  - a clarifying question with context;
  - AI down and invalid plan both fall back to the offline parser;
  - daily limit: notice once, then basic mode;
  - **prompt injection**: a model "told" to delete another user's task finds nothing, and the other user's data is untouched;
  - complete and delete only after a tap;
  - multiple actions; HTML in model text is escaped; time in the past is refused.
- Voice: the recognised text is shown first; a reminder is created only after "Do it"; save as note;
  too long → refused without calling the API; transcription error; voice disabled.
- Alembic: `upgrade head` → `check` → `downgrade base` passes with the new migration.
- `ruff check`: clean.

### NOT verified yet (honest list)
- **Real API calls to Claude or OpenAI** were not made: no API keys, and making them costs money.
  Recognition quality on real phrases, latency and cost per request are therefore not measured yet.
  To verify, follow `docs/SETUP_UK.md` step 3b and checks 16–24.
- The OpenAI default model id `gpt-6.2-astra` and `gpt-transcribe` were taken from the OpenAI docs on 2026-12-07. Their prices were not checked.
- Real Telegram voice download (`bot.download`) is replaced by a stub in tests.
- Everything from stage 1's list (PostgreSQL, real Telegram client, docker compose) is still pending.

### Known limitations / decisions
- The DB transaction stays open while the AI call runs (up to `AI_TIMEOUT_SECONDS` × 3 attempts). This is fine for a
  10+10 connection pool at portfolio scale. At high load, the AI call should move outside the transaction.
- A failed AI call still counts against the daily quota. This is deliberate, so errors cannot be used to get unlimited requests.
- Keyword search for complete/delete uses simple stems. Very different wording ("the call" vs "phone Anna") may not match;
  the bot then says nothing was found.
- Voice requires OpenAI, because Anthropic has no speech-to-text API. faster-whisper is documented as an option, not bundled.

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
3. Stage 2 is done; see above.

## Next steps (after stage 6)
1. At the very end, together with the user: Docker + token + PostgreSQL, manual checks 1–44 from `docs/SETUP_UK.md`
   (AI checks 16–24 need an API key; Mini App checks 34–43 need an HTTPS tunnel; 44 = load test on PostgreSQL).
2. Record the demo video (`docs/uk/VIDEO_SCRIPT.md`), then publish to GitHub with the author's approval.

### Change after stage 5 (2026-12-07): default AI model → Claude Haiku 5.5
- `CLAUDE_MODEL` now defaults to `claude-haiku-5-5` (was `claude-opus-5-5`): $0.10 / $0.50 per 1M tokens instead of
  $4 / $20. Intent parsing is a short, structured task, so the cheaper model fits. Opus stays one `.env` line away.
- Request shape checked against the Anthropic docs: Haiku 5.5 accepts `effort: low` and JSON-schema output; it has
  no server-side refusal fallback, so it is called without that beta (the code already did this).
- New test `test_default_claude_model_is_haiku`; the Haiku request-shape test is stricter. 236 tests pass, ruff clean.
- Not verified: a real call to the Anthropic API (needs an API key; manual checks 16–24).

### First run on the author's PC (2026-12-07)
- Docker Desktop + PostgreSQL 17: `migrate`, `bot`, `worker`, `api` start cleanly; the bot connects to real Telegram.
- Mini App opened in real Telegram through a Cloudflare quick tunnel (`WEBAPP_URL`): the author confirmed it works.
- Full test suite on PostgreSQL: 234 passed, 1 skipped, 1 failed. The failure was a race in the test helper,
  not in the bot: parallel onboarding read the last button of *any* chat and cleared the shared call log. On SQLite
  the updates ran one at a time, so it never showed. Fixed with per-chat `last_markup(chat_id)`; `test_bot_flows.py`
  passes 3/3 runs on PostgreSQL and on SQLite.
- The author's account filled with the demo week (12 tasks, 3 reminders, 3 notes, 1 list) for the demo video.
- Graceful worker shutdown: `docker compose stop` used to kill the worker after 10 s (exit 137). In a container the
  process is PID 1, where SIGTERM without a handler is ignored. The worker now handles SIGTERM/SIGINT, finishes the
  pass in progress and exits. Measured in Docker: stopped in 1.2 s, exit code 0. `stop_grace_period: 30s` gives a
  large pass (300 reminders ≈ 12 s) time to finish. 2 new tests; 238 pass.
