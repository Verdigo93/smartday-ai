"""Application settings loaded from environment variables (and optional .env file)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator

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
    # messages sent in parallel by the worker (still within the rate limits below)
    worker_send_concurrency: int = 8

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
    claude_model: str = "claude-haiku-5-5"  # fast and cheap; enough for intent parsing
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

    # Telegram Mini App (stage 4). WEBAPP_URL must be HTTPS for Telegram to open it.
    webapp_url: str = ""
    webapp_auth_max_age: int = 86400  # seconds an initData signature stays valid
    api_host: str = "0.0.0.0"
    api_port: int = 8080
    api_rate_limit_per_minute: int = 120

    # Public demo bot (stage 3): /demo sample data, stricter limits, data wiped after a TTL
    demo_mode: bool = False
    demo_ttl_hours: int = 24
    demo_ai_daily_limit: int = 10
    demo_max_records: int = 50

    log_level: str = "INFO"

    @model_validator(mode="after")
    def _demo_limits(self) -> Settings:
        """In demo mode the stricter limits win over anything set for production."""
        if self.demo_mode:
            cap = self.demo_max_records
            self.ai_daily_limit = min(self.ai_daily_limit, self.demo_ai_daily_limit)
            self.max_tasks_per_user = min(self.max_tasks_per_user, cap)
            self.max_notes_per_user = min(self.max_notes_per_user, cap)
            self.max_reminders_per_user = min(self.max_reminders_per_user, cap)
            self.max_lists_per_user = min(self.max_lists_per_user, 5)
            self.max_items_per_list = min(self.max_items_per_list, cap)
            self.voice_max_seconds = min(self.voice_max_seconds, 30)
        return self

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _parse_ids(cls, v: object) -> object:
        if isinstance(v, str):
            return [int(x) for x in v.replace(";", ",").split(",") if x.strip()]
        if isinstance(v, int):
            return [v]
        return v

    @field_validator("webapp_url")
    @classmethod
    def _https_only(cls, v: str) -> str:
        v = v.strip()
        if v and not v.startswith("https://"):
            raise ValueError("WEBAPP_URL must start with https:// (Telegram opens Mini Apps over HTTPS only)")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
