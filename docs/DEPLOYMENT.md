# Deployment guide

SmartDay AI runs as five Docker Compose services: `db` (PostgreSQL 17), `migrate` (Alembic, runs once),
`bot` (aiogram, long polling), `worker` (reminders and digests), and `api` (FastAPI and the built Mini App).

The bot uses **long polling**, so it needs no public port. The only service the internet must reach is `api`.
Telegram opens the Mini App only over HTTPS, so it needs an HTTPS address in front of it. If you don't need
the Mini App, skip the HTTPS steps.

> Status: this guide is written for the code in this repository. The Docker setup has not yet been run on a real
> server. A run on a PC with Docker Desktop is part of the final manual check
> ([SETUP_UK.md](SETUP_UK.md), checks 1–44).

Choose a path:

| | A. Your own PC | B. A small Linux server (VPS) |
|---|---|---|
| Good for | demos, recording a video, development | a bot that runs 24/7 for real users |
| Cost | free | a VPS with 1–2 GB RAM, usually from about $5 a month |
| HTTPS for the Mini App | a temporary tunnel (address changes on every start) | your domain + automatic certificate |
| Runs when | the PC is on | always |

## Before you start (both paths)

1. **Create the bot.** Open [@BotFather](https://t.me/BotFather), send `/newbot`, and copy the token.
2. **Find your Telegram id** for the admin panel: send any message to [@userinfobot](https://t.me/userinfobot).
3. **Get the code:** `git clone <repository-url> smartday-ai && cd smartday-ai`
4. **Create `.env`:** `cp .env.example .env` (Windows: `copy .env.example .env`). Then set:

| Variable | Value |
|---|---|
| `BOT_TOKEN` | the token from BotFather |
| `POSTGRES_PASSWORD` | a long random string of letters and digits |
| `ADMIN_IDS` | your Telegram id |
| `DEFAULT_LANGUAGE`, `DEFAULT_TIMEZONE` | e.g. `en`, `Europe/London` |
| `AI_PROVIDER` + key | optional: `claude` + `ANTHROPIC_API_KEY`, or `openai` + `OPENAI_API_KEY`. Without it the bot runs in basic mode at no cost |
| `WEBAPP_URL` | the HTTPS address of `api`, with a trailing `/`. Set it once you have one (see below) |

`.env` holds secrets: it is listed in `.gitignore` and `.dockerignore`, so it never goes to Git or into the image.

## A. Your own PC (Windows, macOS, Linux)

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/). On Windows choose
   **All-users installation** with **WSL 2**. The per-user option cannot turn on the "Virtual Machine Platform"
   feature that Docker needs.
2. Start everything:
   ```bash
   docker compose up -d --build
   docker compose ps            # migrate: Exited (0); db, bot, worker, api: running
   docker compose logs -f bot worker
   ```
3. Write `/start` to your bot in Telegram.
4. **Mini App over a temporary tunnel** (optional): install
   [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
   (free, no account), run `cloudflared tunnel --url http://localhost:8080`, copy the
   `https://….trycloudflare.com` address into `WEBAPP_URL`, then run `docker compose up -d`.
   The address changes every time the tunnel restarts.

To stop: `docker compose down`. Your data stays in the `pgdata` volume. **Never** use `down -v` unless you mean
to erase it.

## B. A Linux server (Ubuntu 24.04 LTS)

**1. Prepare the server** (as a user with `sudo`):

```bash
sudo apt update && sudo apt -y upgrade
curl -fsSL https://get.docker.com | sudo sh        # Docker Engine + Compose plugin (official script)
sudo usermod -aG docker $USER && newgrp docker
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
```

PostgreSQL (`5432`) and the API (`8080`) are published on `127.0.0.1` only (see `docker-compose.yml`), so they
can't be reached from outside even without the firewall.

**2. Start SmartDay:** clone the repository, create `.env` as described above, then:

```bash
docker compose up -d --build
docker compose ps
```

**3. HTTPS for the Mini App.** Point a domain or subdomain (e.g. `app.example.com`) to the server's IP with a DNS
`A` record. Then put a reverse proxy with automatic Let's Encrypt certificates in front of `api`. With
[Caddy](https://caddyserver.com/docs/install#debian-ubuntu-raspbian) the whole configuration is
`/etc/caddy/Caddyfile`:

```
app.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

```bash
sudo systemctl reload caddy
```

Set `WEBAPP_URL=https://app.example.com/` in `.env`, then run `docker compose up -d`. The bot sets the
**SmartDay** menu button by itself when it starts.

**4. Backups.** Run a daily database dump and keep 14 days (`crontab -e`):

```
30 3 * * * cd /home/USER/smartday-ai && docker compose exec -T db pg_dump -U smartday -Fc smartday > backups/smartday-$(date +\%F).dump && find backups -name '*.dump' -mtime +14 -delete
```

Create the folder first: `mkdir -p backups`. Copy backups off the server too. To restore:
`docker compose exec -T db pg_restore -U smartday -d smartday --clean < backups/smartday-YYYY-MM-DD.dump`.

## Updating

```bash
git pull
docker compose up -d --build      # migrate applies new migrations before bot, worker and api start
```

Reminders are stored in the database and claimed with leases, so a restart loses nothing. A reminder that was
being sent at the moment of the restart is retried. In the rare worst case it arrives twice; it is never lost.

## Monitoring

- `/admin` → **🩺 System** in Telegram (admins only) shows:
  - database ping;
  - AI provider status;
  - the worker heartbeat;
  - the reminder queue and digests that are due.
- `/admin` → **🐞 Errors** shows the last 24 hours, grouped by error type and place (never message text).
- `docker compose logs --since 1h bot worker api` shows the logs. They contain ids and error types only.

## Sizing and limits

- A load test with 300 users writing at the same moment gave 0 errors and about 90 messages/s
  ([TESTING.md](TESTING.md)). That ran on SQLite on a laptop; PostgreSQL has not been measured yet.
- Outgoing messages are capped by Telegram (~25–30 messages/s per bot). 300 reminders due in the same minute are
  all delivered within about 12 seconds.
- For one server, the defaults (`WORKER_SEND_CONCURRENCY=8`, a database pool of up to 20 connections per service) need no tuning.

## Running more than one copy

- **worker:** safe to run several (`docker compose up -d --scale worker=2`). Rows are claimed with
  `FOR UPDATE SKIP LOCKED`.
- **bot:** run exactly one with long polling. Telegram allows only one `getUpdates` consumer per token.
- **api:** stateless, so you can run several behind the proxy.

## Security checklist

- [ ] `.env` is not in Git, and `POSTGRES_PASSWORD` is long and random.
- [ ] Only ports 22, 80 and 443 are open.
- [ ] `ADMIN_IDS` lists only your own id(s).
- [ ] `AI_DAILY_LIMIT` is set, and your Anthropic/OpenAI account has a monthly spend limit.
- [ ] Backups run and have been restored at least once.
- [ ] For a public demo: `DEMO_MODE=true` (accounts are erased after 24 h, stricter limits).
