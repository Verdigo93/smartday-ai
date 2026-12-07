# Stage 1: build the Mini App (React + Vite) into static files
FROM node:24-alpine AS webapp
WORKDIR /webapp
COPY webapp/package.json webapp/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY webapp/ ./
RUN npm run build

# Stage 2: Python runtime for the bot, worker, API and migrations
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
RUN useradd --create-home --uid 1000 app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini .
COPY migrations ./migrations
COPY smartday ./smartday
COPY --from=webapp /webapp/dist ./webapp/dist

USER app
CMD ["python", "-m", "smartday.bot"]
