# Upwork materials

Text ready to paste into an Upwork profile. Everything here describes only what this repository contains.
Do not add years of experience, client names or results that are not real.

> This folder is meant for the author. Before the repository goes public, decide whether to keep it there or
> move it out. A cover-letter template on a public GitHub page is harmless, but it is not meant for clients.

## 1. Portfolio entry

**Project title** (Upwork allows about 70 characters)

> AI Telegram Assistant: Tasks, Reminders, Mini App (Python + React)

**Your role**

> Full-stack developer: architecture, bot, reminder engine, AI integration, Mini App, tests, deployment

**Project description**

> SmartDay AI is a Telegram assistant that turns plain messages into tasks, reminders, notes and shared shopping
> lists. "Remind me tomorrow at 10 to call my client" becomes a reminder at 10:00. It works in Ukrainian,
> English and Russian.
>
> What I built:
> • Chat bot (Python, aiogram 3) with an inline calendar, recurring reminders, time zones, quiet hours, undo,
>   daily digests and weekly stats
> • AI layer (Claude or OpenAI) with a strict JSON schema, confirmation before delete, a daily cost cap and an
>   automatic offline fallback
> • Voice notes: speech-to-text, then confirm before acting
> • Telegram Mini App (React + TypeScript): Today, Tasks, Calendar, Stats, Lists, light and dark theme, Telegram sign-in
> • Reliable reminder worker: PostgreSQL leases, retries, Telegram rate limits, no double sends between workers
> • Admin panel with anonymous totals only, data export (JSON/CSV/iCalendar), delete-my-data
>
> Quality: 249 automated tests, 87 % branch coverage. A load test with 300 simultaneous users found a
> connection-pool bottleneck; after the fix the rerun had 0 errors.
>
> Stack: Python 3.12, aiogram, SQLAlchemy, PostgreSQL, Alembic, FastAPI, React, TypeScript, Docker Compose

**Skills to tag:** Telegram Bot · Python · aiogram · PostgreSQL · FastAPI · React · TypeScript · OpenAI API ·
Anthropic Claude · Docker · API Integration · Automation

**Media:** `docs/assets/showcase.png` as the cover image, then 3–4 single screenshots from `docs/screenshots/`,
then the demo video (YouTube link, unlisted is fine), then the GitHub link.

## 2. Cover letter templates

Keep the letter short. The first two lines are what the client sees in the list, so they must be about the
client's task, not about you. Replace everything in `[brackets]`.

### A. Telegram bot with reminders, schedules or notifications

> Hi [name], you need [their goal in their words, e.g. "a bot that reminds your clients about appointments"].
> I have built exactly this kind of engine and can show it working.
>
> My Telegram assistant SmartDay AI sends reminders from a separate worker. Reminders are not lost on restart, are not
> doubled by parallel workers, follow time zones and daylight-saving changes, and stay within Telegram's rate limits. With 300
> reminders due in the same minute, all were delivered in about 12 seconds. Code and video: [GitHub link] ·
> [video link]
>
> For your project I would: [2–3 concrete steps from their brief].
>
> One question before I estimate: [the most important unclear point in their brief]?

### B. AI / ChatGPT / Claude bot

> Hi [name], for [their use case] the hard part is not calling the AI, it's making the bot safe and predictable
> when the AI is wrong, slow or expensive.
>
> In my SmartDay AI bot the model can only return actions from a fixed list. Every action is checked against a
> strict schema, and deleting anything needs the user's tap. If the AI fails or the daily budget is used up, the
> bot falls back to a built-in parser, so users never see an error. Code and video: [GitHub link] · [video link]
>
> I'd suggest [model / approach for their case] and a per-user daily cap of [N] requests to keep your costs
> predictable.
>
> Question: [their data / languages / volume]?

### C. Telegram Mini App / web app

> Hi [name], I've built a Telegram Mini App with React and TypeScript. It follows the user's Telegram theme in
> light and dark mode and signs users in through Telegram's signed data, so there are no passwords. The backend
> is FastAPI, and every request is checked server-side.
> Screenshots and code: [GitHub link]
>
> For your app: [screens they need]. [One question].

## 3. Before you send a proposal

- Read the brief twice and answer **their** question in the first sentence.
- Attach the video or a screenshot only if it matches their task.
- Never promise a deadline before you have asked about the unclear parts.
- If the job needs something this project does not show (payments, a CRM integration, WhatsApp), say what you
  would do and how you would check it. Don't claim you have already done it.
