"""Speech-to-text for voice messages.

``VOICE_PROVIDER=openai`` uses the OpenAI transcription API (``VOICE_MODEL``,
default ``gpt-transcribe``). Telegram voice notes are OGG/Opus, which the API
accepts directly, so no conversion (and no ffmpeg) is needed.

A local alternative (faster-whisper) is described in the README; it is not
bundled because it needs ~1-2 GB of extra disk/RAM per container.
"""

from __future__ import annotations

import logging
from typing import Protocol

from smartday.ai.providers import AIError
from smartday.config import Settings

log = logging.getLogger(__name__)


class Transcriber(Protocol):
    async def transcribe(self, audio: bytes, filename: str) -> str: ...


class OpenAITranscriber:
    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        import openai

        self._openai = openai
        self.client = openai.AsyncOpenAI(api_key=api_key, timeout=timeout, max_retries=2)
        self.model = model

    async def transcribe(self, audio: bytes, filename: str) -> str:
        o = self._openai
        try:
            res = await self.client.audio.transcriptions.create(model=self.model, file=(filename, audio))
        except o.APIStatusError as e:
            raise AIError(f"transcription: HTTP {e.status_code}") from e
        except o.APIConnectionError as e:
            raise AIError("transcription: connection error") from e
        return (getattr(res, "text", "") or "").strip()


def make_transcriber(settings: Settings) -> Transcriber | None:
    if settings.voice_provider != "openai":
        return None
    key = settings.openai_api_key.get_secret_value()
    if not key:
        log.warning("VOICE_PROVIDER=openai but OPENAI_API_KEY is empty: voice messages are disabled")
        return None
    return OpenAITranscriber(key, settings.voice_model, settings.ai_timeout_seconds)
