# Brand and logo

<img src="assets/logo.svg" width="120" alt="SmartDay AI logo"> &nbsp; <img src="assets/wordmark.svg" width="420" alt="SmartDay AI wordmark">

**Name:** SmartDay AI · **Tagline:** *Your life. Organized smarter.*

## Logo concept

The mark is a sunrise in which the sun is a completed task:

- **The rising sun** stands for the start of the day. The bot's morning plan is the first thing a user sees.
- **The check mark** inside the sun stands for the first task done. The product is about finishing, not only
  listing.
- **The horizon and two lines below it** are the rest of the day's plan, getting lighter the further away they
  are.
- **The rounded square** is the same shape as a Telegram app icon, so the logo looks at home in the chat list and
  the Mini App menu.

It is drawn as plain SVG geometry (no fonts, no images), so it stays sharp from 16 px to a poster. A ready
640×640 PNG for the bot's profile picture is in `assets/avatar-640.png`.

## Colours

| Role | Colour | Used in |
|---|---|---|
| Primary blue | `#2f7cf6` (gradient `#3b8bff` → `#1d4fd8`) | logo background, buttons, links, active tab |
| Sun amber | `#f59f0a` (light `#ffd166`) | sun, streak badge, highlights |
| Success green | `#22b35e` | completed, list progress |
| Ink | `#0f1115` / dark mode `#eef0f4` | text |

Inside Telegram the Mini App takes its colours from the user's Telegram theme. These brand colours are the
fallback in a plain browser and the reference for marketing materials.

## Typography

The system UI font: SF Pro on Apple devices, Segoe UI Variable on Windows, Roboto on Android. The app feels
native on every device and loads no font files. Headings are bold with slightly tight letter spacing; body text
is regular.

## Files

| File | Use |
|---|---|
| `assets/logo.svg` | app icon, favicon, any size |
| `assets/avatar-640.png` | bot profile picture: upload in @BotFather → `/setuserpic` |
| `assets/wordmark.svg` | README header, video title card (text turns light when the viewer's system uses dark mode) |
| `assets/showcase.png` | portfolio cover image (2600×1300) |
| `screenshots/*.png` | single screens, light and dark, 780×1688 |
