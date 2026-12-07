# Case study: SmartDay AI

**An AI personal assistant inside Telegram: chat bot, Mini App, reminder engine.**
Portfolio project · 2026 · Python, aiogram, PostgreSQL, FastAPI, React, Claude / OpenAI

![SmartDay AI Mini App](assets/showcase.png)

## The problem

People already keep their day in Telegram. They note things in "Saved Messages", forward posts to themselves,
and send voice notes saying "don't forget…". All of it is unstructured, so nothing reminds them, nothing is
shared with family, and nothing gets counted.

The goal was an assistant that:

- understands requests the way people actually write them, in Ukrainian, English or Russian;
- does not lose or duplicate a reminder;
- keeps each user's data strictly private.

## The solution

| Part | What it does |
|---|---|
| **Chat bot** (aiogram 3) | Tasks, reminders, notes and shared shopping lists, plus an inline calendar, `/undo`, quiet hours, time zones and a morning plan, evening summary and weekly report |
| **Language understanding** | Two layers. An offline parser always works and costs nothing ("tomorrow at 10", "every Monday and Thursday at 7pm", "the last day of the month"). An optional LLM (Claude or OpenAI) handles free-form requests and voice notes |
| **Reminder engine** | A separate worker process with RFC 5545 recurrence, DST-safe local times, database leases (`FOR UPDATE SKIP LOCKED`), retries and Telegram flood-control handling |
| **Mini App** (React + TypeScript) | Today, Tasks, Calendar, Stats and Lists inside Telegram. It follows the user's Telegram theme and signs users in through Telegram's signed `initData` (no passwords) |
| **Operations** | Docker Compose, Alembic migrations, an admin panel with anonymous totals only, demo mode with auto-cleanup, and data export to JSON / CSV / iCalendar |

## Engineering decisions worth noting

- **The AI never touches the database directly.** The model returns at most 3 actions from a fixed list. They
  are validated against a strict JSON schema and Pydantic, then run through the same user-scoped services as the
  buttons. Completing or deleting always asks the user to confirm with a tap. Prompt-injection text inside a
  message therefore can't reach another user's data or run a bulk delete.
- **AI is an upgrade, not a dependency.** On a timeout, error, refusal, invalid output or exhausted daily quota,
  the bot quietly falls back to the offline parser. The bot keeps working without an API key, and AI costs are
  capped per user per day.
- **Reminders: at least once. Digests: at most once.** A lost reminder is worse than a repeated one, and for a
  digest it is the other way round. Each policy is implemented and tested on purpose, including restarts in the
  middle of sending.
- **Privacy by construction.** Every repository query takes the user id. Logs record ids and error types, never
  text. The admin panel has no screen that could show a user's content.

## Measured results

| Metric | Result |
|---|---|
| Automated tests | 236 Python (pytest) + 13 frontend (vitest), all passing |
| Coverage | 89.5 % lines, 87.0 % lines + branches |
| Load test, 300 users at the same moment, 2 400 chat messages | 0 errors, ~92 messages/s |
| 300 reminders due in the same minute | all delivered in 12.2 s; Telegram's rate limit allows 12.0 s at best |
| Mini App bundle | ≈ 81 KB gzip, no UI or chart libraries |

**What the load test changed.** The first run failed because the database connection pool was exhausted: the
bot held a transaction open while it waited for Telegram's reply. The fix commits before every Telegram API
call. It gave about 10× the throughput with 0 errors. Parallel sending inside the rate limiter took reminders
from about 8 to 25 messages/s. Details: [TESTING.md](TESTING.md).

**Honest limits.**

- The load test ran on SQLite on a laptop, with an emulated Telegram API. PostgreSQL has not been measured yet.
- The bot is shown on video and is not hosted 24/7.
- Real Telegram and real AI calls are part of the final manual checklist.

## Stack

Python 3.12 · aiogram 3 · SQLAlchemy 2 (async) · Alembic · PostgreSQL 17 · FastAPI · React 19 · TypeScript ·
Vite · Anthropic and OpenAI APIs · Docker Compose · pytest · vitest · ruff

## What a client gets from a project like this

- A bot that keeps working when the AI provider is down or the budget is used up.
- Reminders and scheduled messages that survive restarts and respect Telegram's limits.
- Clear data boundaries: private user content stays private, even from the admin.
- Tests and a load test, so changes can be made later without fear.
- A written deployment guide and a Docker setup, so moving from a laptop to a server is a documented procedure, not guesswork.
