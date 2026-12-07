"""Telegram delivery with rate limiting and retries.

Official limits (core.telegram.org/bots/faq): about 30 messages/second
overall and no more than 1 message/second to the same chat. We stay below
that with a global token pacing and a per-chat interval, and honour
``RetryAfter`` (HTTP 429) exactly as Telegram requests.
"""

from __future__ import annotations

import asyncio
import enum
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)

log = logging.getLogger(__name__)


class SendResult(enum.Enum):
    OK = "ok"
    BLOCKED = "blocked"  # user blocked the bot / chat gone: stop sending
    FAILED = "failed"  # temporary problem: retry later


class RateLimiter:
    def __init__(
        self,
        per_second: float,
        per_chat_interval: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._sleep = sleep or asyncio.sleep
        self._interval = 1.0 / per_second
        self._chat_interval = per_chat_interval
        self._clock = clock
        self._next_global = 0.0
        self._chat_next: dict[int, float] = {}
        self._lock = asyncio.Lock()

    def pause(self, seconds: float) -> None:
        """Telegram asked us to slow down (HTTP 429): every sender waits, not only the one that got it."""
        self._next_global = max(self._next_global, self._clock() + seconds)

    async def wait(self, chat_id: int) -> None:
        async with self._lock:
            now = self._clock()
            ready = max(now, self._next_global, self._chat_next.get(chat_id, 0.0))
            self._next_global = ready + self._interval
            self._chat_next[chat_id] = ready + self._chat_interval
            if len(self._chat_next) > 10_000:  # forget old chats
                self._chat_next = {k: v for k, v in self._chat_next.items() if v > now}
        delay = ready - now
        if delay > 0:
            await self._sleep(delay)


async def deliver(
    call: Callable[[], Awaitable[Any]],
    limiter: RateLimiter,
    chat_id: int,
    *,
    max_attempts: int = 4,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> SendResult:
    sleep = sleep or asyncio.sleep
    for attempt in range(1, max_attempts + 1):
        await limiter.wait(chat_id)
        try:
            await call()
            return SendResult.OK
        except TelegramRetryAfter as e:
            log.warning("telegram flood control, retry after %ss", e.retry_after)
            limiter.pause(float(e.retry_after) + 0.5)  # the next limiter.wait() sleeps it off
        except TelegramForbiddenError:
            return SendResult.BLOCKED
        except TelegramBadRequest as e:
            if "chat not found" in str(e).lower() or "user is deactivated" in str(e).lower():
                return SendResult.BLOCKED
            log.error("telegram bad request while sending: %s", type(e).__name__)
            return SendResult.FAILED
        except (TelegramNetworkError, TelegramServerError, TimeoutError) as e:
            log.warning("temporary telegram error (%s), attempt %d", type(e).__name__, attempt)
            await sleep(min(2 ** attempt, 30))
    return SendResult.FAILED
