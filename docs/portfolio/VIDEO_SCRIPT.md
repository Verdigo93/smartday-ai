# Demo video script

**Goal:** in 75–90 seconds, show a client that the bot works, is smart, is reliable and looks good.
Make one horizontal video (16:9) for Upwork and YouTube, and one optional 30-second vertical cut (9:16) for
Shorts or Reels.

**Format:** a screen recording with on-screen captions and quiet background music. A voice-over is optional; the
captions carry the story, so the video works muted (most people watch muted).

## Preparation (once)

1. Run the bot on your PC ([DEPLOYMENT.md](../DEPLOYMENT.md), path A) with:
   - `AI_PROVIDER=claude` and an API key, so free-form requests work;
   - `WEBAPP_URL` pointing to a tunnel, so the 📱 Mini App button appears.
2. Use a **clean Telegram account or a test account**. No private chats, names or notifications should be
   visible. Turn on "Do not disturb" in Windows.
3. In the bot: `/settings` → language → English, then `/demo` to fill a realistic week (needs `DEMO_MODE=true`; switch it off
   again afterwards).
4. Telegram Desktop: one window, about 1280×800. Settings → Interface scale 125 % so the text is
   readable in the video.
5. Recording:
   - **Xbox Game Bar** is built into Windows: `Win + G` → ⏺ Record (records the active window);
   - or **OBS Studio** (free), if you already use it.
6. Editing: **CapCut**. Captions use a large rounded font with 1–2 key words in the accent colour
   (`#2f7cf6` blue, `#f59f0a` amber).

Record each scene as a separate short clip. Retakes are easier that way.

## Scenes (16:9, about 85 s)

| # | Time | On screen (what you do) | Caption on screen |
|---|---|---|---|
| 1 | 0–5 s | Logo `docs/assets/avatar-640.png` on a white background, then the chat appears | **SmartDay AI** — your day, organised in Telegram |
| 2 | 5–15 s | Type: `Remind me tomorrow at 10 AM to call my client` → the bot confirms | Just write. **It understands.** |
| 3 | 15–23 s | Type: `Add milk, eggs and bread to my shopping list` → three items appear | One message → **three items** |
| 4 | 23–31 s | Send a short voice note: "Pick up the parcel on Friday evening". The bot shows the text and asks **✅ Do it** → tap | Voice notes too, **confirmed** before acting |
| 5 | 31–37 s | Type: `Delete the gift reminder` (create "Buy a gift for Mom on Saturday" before recording) → the bot shows the matching item and asks "are you sure?" | The AI can't delete **anything** without your tap |
| 6 | 37–45 s | A reminder arrives (set one for 1 minute ahead before recording). Tap **+15 min** | Snooze in one tap. **Never lost**, even after a restart |
| 7 | 45–60 s | Tap 📱 → Mini App: Today (progress ring) → Tasks → tick a task → Calendar | A full **app inside Telegram** |
| 8 | 60–68 s | Stats screen; switch Telegram to night mode → the app turns dark | Weekly stats · **light & dark** |
| 9 | 68–76 s | Back in the chat: `/export` → choose `.ics` → the file arrives | Your data is yours: **export or delete** anytime |
| 10 | 76–85 s | `docs/assets/showcase.png`, then text on a plain background | 249 tests · 300 users load-tested · Python · React · PostgreSQL<br>**Code on GitHub →** [link] |

## Optional voice-over (English, calm pace)

> SmartDay AI is a personal assistant inside Telegram.
> Write the way you talk, and it creates reminders, tasks and shopping lists. Voice notes work too.
> The AI never acts blindly: deleting always needs your confirmation.
> Reminders are reliable. They survive restarts, respect time zones and Telegram's limits.
> And there's a full app inside Telegram, with a calendar and weekly stats, in light and dark mode.
> Two hundred and forty-nine automated tests, and load-tested with three hundred users at once.
> The code is on GitHub.

## Vertical cut (9:16, 30 s)

Scenes 2 → 4 → 7 → 8 → 10, each 5–6 s. Crop to the chat or the Mini App: the Mini App is already vertical. Use
1–2 big words per caption ("Just write", "Voice too", "Full app", "Dark mode", "Code on GitHub").

## Checklist before publishing

- [ ] No real names, phone numbers, tokens or private chats appear in any frame (check frame by frame around
      Telegram's top bar and notifications).
- [ ] The bot token is not shown. If `.env` appeared on screen, revoke the token in @BotFather.
- [ ] Captions have no typos, and the music is royalty-free (CapCut's library or the YouTube Audio Library).
- [ ] Upload to YouTube as **Unlisted**, then add the link to the README, the Upwork portfolio and the case study.
