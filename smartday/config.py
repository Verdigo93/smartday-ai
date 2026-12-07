"""Application settings loaded from environment variables (and optional .env file)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator

from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    bot_token: str = Field(default="", description="Telegram bot token from @BotFather")
    database_url: str = "postgresql+asyncpg://smartday:smartday@localhost:5432/smartday"

    default_language: str = "uk"
    default_timezone: str = "Europe/Kyiv"
    admin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)

    # Reminder worker
    worker_interval_seconds: int = 20
    worker_batch_size: int = 100
    worker_lease_seconds: int = 120

    # Telegram broadcast limits (official FAQ: ~30 msg/s overall, 1 msg/s per chat)
    send_global_per_second: float = 25.0
    send_per_chat_interval: float = 1.0

    # Anti-spam
    rate_limit_per_minute: int = 40

    # Per-user limits (protect the database from abuse)
    max_tasks_per_user: int = 2000
    max_notes_per_user: int = 2000
    max_reminders_per_user: int = 500
    max_lists_per_user: int = 50
    max_items_per_list: int = 300

    undo_window_minutes: int = 60

    # AI (stage 2). "none" = basic mode with the offline parser only.
    ai_provider: Literal["none", "claude", "openai"] = "none"
    anthropic_api_key: SecretStr = SecretStr("")
    claude_model: str = "claude-opus-5-5"
    claude_effort: Literal["low", "medium", "high"] = "low"
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-6.2-astra"
    ai_timeout_seconds: float = 30.0
    # AI requests (text understanding + voice transcription) per user per local day
    ai_daily_limit: int = 30

    # Voice messages: "openai" (uses OPENAI_API_KEY) or "none"
    voice_provider: Literal["none", "openai"] = "none"
    voice_model: str = "gpt-transcribe"
    voice_max_seconds: int = 120
    log_level: str = "INFO"

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _parse_ids(cls, v: object) -> object:
        if isinstance(v, str):
            return [int(x) for x in v.replace(";", ",").split(",") if x.strip()]
        if isinstance(v, int):
            return [v]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
