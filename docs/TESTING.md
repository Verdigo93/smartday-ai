# Testing and performance report

Stage 5 · 2026-12-07 · Python 3.12.10, Windows 10, SQLite test database.

## Summary

| Check | Result |
|---|---|
| Python tests (`pytest`) | **238 passed**, 0 failed, ~60 s |
| Mini App tests (`vitest`) | **13 passed** |
| Type check (`tsc --strict`) and lint (`ruff`) | clean |
| Coverage, lines | **89.5 %** |
| Coverage, lines + branches | **87.0 %** |
| Load test, 300 simultaneous users | **0 errors** in all 4 scenarios |

## Coverage by area

Measured with `pytest --cov=smartday --cov-branch`.

| Area | Statements | Lines | Lines + branches |
|---|---|---|---|
| `smartday/services` — business rules | 1015 | 94% | 92% |
| `smartday/parsing` — dates, recurrence, time zones | 476 | 93% | 90% |
| `smartday/ai` — providers, schema, quota | 268 | 94% | 94% |
| `smartday/api` — Mini App API, signature check | 462 | 90% | 88% |
| `smartday/worker` — reminders, digests | 339 | 88% | 86% |
| `smartday/bot` — views, keyboards, middlewares | 1052 | 86% | 83% |
| `smartday/bot/handlers` — Telegram handlers | 908 | 83% | 80% |
| `smartday/db`, `repositories`, `i18n`, config | 388 | 93–99% | 90–96% |

**What is deliberately not covered:** process entry points (`python -m smartday.bot / .worker / .api`, they only
read settings and start loops), `logging_setup`, the dev-only `devlink` CLI, and real network calls to Telegram,
Anthropic and OpenAI (tests use an in-memory Telegram API and fake AI providers, so tests cost nothing).

## What the tests check

| File | Tests | Focus |
|---|---|---|
| `test_parser.py` | 67 | "tomorrow at 10", "every Monday", UA / EN / RU wording, DST, month ends |
| `test_ai.py` | 52 | strict action schema, fallback to basic mode, daily quota, voice limits, no SDK calls |
| `test_stage3.py` | 22 | digests at most once, statistics, export JSON / CSV / ICS, delete-all, admin, demo |
| `test_bot_flows.py` | 19 | the real aiogram dispatcher: onboarding, menus, undo, shared lists, isolation |
| `test_services.py` | 18 | limits, validation, per-user isolation of every query |
| `test_api.py` | 17 | initData signature (genuine / altered / expired / other bot), 401 / 404 / 409 / 422 / 429, isolation |
| `test_worker.py` | 11 | no duplicates across restarts, retries, flood control, blocked users, quiet hours |
| `test_recurrence.py` | 9 | RFC 5545 rules, DST-safe conversion |
| `test_i18n_and_schema.py` | 9 | identical keys and placeholders in 3 languages |
| `test_chat_flows.py` | 6 | inline date picker (all paths, stale buttons), notes, foreign task ids |
| `test_stage5.py` | 8 | performance guarantees below |
| `webapp/src/__tests__` | 13 | i18n parity, calendar grid, API client |

## Load test

`python -m loadtest.run --users 300` runs the production code with 300 users at the same moment. Only the
Telegram API is emulated, with an **80 ms** round trip per call (a realistic value; from a European server it is
usually 20–80 ms). Every user has a realistic week of data (tasks, reminders, notes, a shopping list).

| Scenario | What happens |
|---|---|
| Bot | all 300 users each send 8 messages at once (commands, a task, a reminder in free text): 2 400 updates |
| Mini App API | all 300 users open the app at once: profile, dashboard, create + complete a task, calendar, stats, lists, tasks |
| Reminders | 300 reminders are due in the same minute (the "08:00 spike") |
| Digests | 300 morning digests are due in the same minute |

### Results: before and after optimisation (300 users, SQLite)

| Scenario | Before | After |
|---|---|---|
| Bot, 2 400 messages | **failed**: database connection pool exhausted (original code stopped with an error; with the first fixes: 207 errors, 9 msg/s, 260 s) ¹ | **0 errors**, 92 msg/s, all done in 26 s |
| Mini App API, 2 400 requests | not reached (the run stopped at the bot step) | 0 errors, 99 req/s |
| Reminders, 300 at once | 8 msg/s measured with 20 users ² → about 37 s for 300 | **25 msg/s**: the last one 12.2 s late (Telegram's limit allows 12.0 s) |
| Digests, 300 at once | 8 msg/s measured with 20 users ² | **24 msg/s**, 12.3 s |

¹ Two runs: the original code, and the code with every fix except commit-before-send. Both failed for the same reason.
² The 300-user "before" run stopped before these steps; the rate comes from the same test with 20 users on the original code.

Latency in the "after" run (p50 / p95 / max): bot 2.8 / 6.8 / 11.0 s, API 3.1 / 4.6 / 4.7 s. These are queueing
times of the worst case — 2 400 requests arriving in the same second. Divided by throughput the bot handles about
**5 500 messages a minute**, far more than several hundred real users produce (people send a message every few
minutes, not 8 at once).

### What was optimised

| Problem found by the load test | Fix | Effect |
|---|---|---|
| The bot kept its database transaction open while waiting for Telegram's reply (~80 ms per message), so the connection pool, not the CPU, limited throughput | `CommitBeforeSend`: the transaction is committed before every Telegram API call. Also the honest order: "saved" is shown only after the data is saved | 10× throughput, 0 errors |
| Dialog state was read from the database 3–4 times per message (absent records were not cached; aiogram read it in a separate connection) | Remember absent records inside the update; aiogram's FSM middleware runs inside our DB session | 1 read per message |
| `last_active_at` was rewritten on every message and every API request | Written at most every 5 minutes | one write less per action |
| Reminders and digests were sent strictly one by one: ~8 msg/s, below Telegram's 25–30 msg/s | Up to `WORKER_SEND_CONCURRENCY` (8) parallel sends under the same rate limiter; on HTTP 429 every sender pauses | at Telegram's limit |

The whole test suite also became faster: 69 s → ~35–60 s.

### Honest limits of this measurement

- **SQLite, not PostgreSQL.** Docker is not available on the test machine. SQLite allows one connection, so it is
  the bottleneck in these numbers; PostgreSQL (pool of 20 connections) is expected to be faster, but that is
  **not measured yet**. The same script runs on PostgreSQL:
  `python -m loadtest.run --db-url postgresql+asyncpg://smartday:<password>@localhost:5432/smartday_load`
  (the target database is wiped, so its name must contain `test` or `load`).
- Telegram is emulated: real Telegram may answer slower at times and enforces its own limits (the bot honours
  `retry_after`).
- AI is off in the load test (basic mode): AI speed depends on the provider, and calling it would cost money.
- One machine (the developer's laptop) generated the load and ran the bot at the same time.

## How to run

```bash
pytest --cov=smartday --cov-branch --cov-report=term --cov-report=html   # report in htmlcov/index.html
cd webapp && npm test && npm run build
python -m loadtest.run --users 300 [--latency 0.08] [--only bot api reminders digests] [--out result.md]
```
