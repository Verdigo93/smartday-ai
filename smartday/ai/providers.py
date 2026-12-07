"""Language-model providers behind one small interface.

``AI_PROVIDER`` in the environment picks the implementation: ``claude``, ``openai`` or ``none``.
Both providers use structured outputs, so the response is JSON that matches
``PLAN_JSON_SCHEMA``. ``parse_plan`` still validates it again before use.

Errors never contain message text. Callers treat any ``AIError`` as "fall back
to the offline parser".
"""

from __future__ import annotations

import logging
from typing import Protocol

from smartday.ai.prompt import SYSTEM_PROMPT
from smartday.ai.schema import PLAN_JSON_SCHEMA, Plan, PlanError, parse_plan
from smartday.config import Settings

log = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 4096


class AIError(Exception):
    """The provider failed (network, quota, refusal, invalid output...)."""


class AIProvider(Protocol):
    name: str

    async def plan(self, user_turn: str) -> Plan: ...


def _validated(raw: str, provider: str) -> Plan:
    try:
        return parse_plan(raw)
    except PlanError as e:
        raise AIError(f"{provider}: invalid plan ({e})") from e


# ------------------------------------------------------------------ Claude (Anthropic)
# Models that accept the server-side refusal fallback (see Anthropic docs, "refusals and fallback").
# Claude Haiku 5.5 (the default) has none, so it is called without the beta.
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-sonnet-5-5"}


class ClaudeProvider:
    name = "claude"

    def __init__(self, api_key: str, model: str, effort: str, timeout: float) -> None:
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=2)
        self.model = model
        self.effort = effort

    async def plan(self, user_turn: str) -> Plan:
        a = self._anthropic
        kwargs = {
            "model": self.model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "system": [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user_turn}],
            "output_config": {
                "format": {"type": "json_schema", "schema": PLAN_JSON_SCHEMA},
                "effort": self.effort,
            },
        }
        try:
            if self.model in _FALLBACK_MODELS:
                resp = await self.client.beta.messages.create(
                    **kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
                )
            else:
                resp = await self.client.messages.create(**kwargs)
        except a.RateLimitError as e:
            raise AIError("claude: rate limited") from e
        except a.AuthenticationError as e:
            raise AIError("claude: bad API key") from e
        except a.APIStatusError as e:
            raise AIError(f"claude: HTTP {e.status_code}") from e
        except a.APIConnectionError as e:
            raise AIError("claude: connection error") from e

        if resp.stop_reason == "refusal":
            raise AIError("claude: refusal")
        if resp.stop_reason == "max_tokens":
            raise AIError("claude: output truncated")
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if not text:
            raise AIError("claude: empty response")
        return _validated(text, self.name)


# ------------------------------------------------------------------ OpenAI
class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        import openai

        self._openai = openai
        self.client = openai.AsyncOpenAI(api_key=api_key, timeout=timeout, max_retries=2)
        self.model = model

    async def plan(self, user_turn: str) -> Plan:
        o = self._openai
        try:
            resp = await self.client.responses.create(
                model=self.model,
                instructions=SYSTEM_PROMPT,
                input=user_turn,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "smartday_plan",
                        "schema": PLAN_JSON_SCHEMA,
                        "strict": True,
                    }
                },
                max_output_tokens=MAX_OUTPUT_TOKENS,
                store=False,  # do not keep user messages on the provider side
            )
        except o.RateLimitError as e:
            raise AIError("openai: rate limited") from e
        except o.AuthenticationError as e:
            raise AIError("openai: bad API key") from e
        except o.APIStatusError as e:
            raise AIError(f"openai: HTTP {e.status_code}") from e
        except o.APIConnectionError as e:
            raise AIError("openai: connection error") from e

        if resp.status == "incomplete":
            raise AIError("openai: output truncated")
        for item in resp.output:
            for part in getattr(item, "content", None) or []:
                if getattr(part, "type", None) == "refusal":
                    raise AIError("openai: refusal")
        text = resp.output_text
        if not text:
            raise AIError("openai: empty response")
        return _validated(text, self.name)


# ------------------------------------------------------------------ factory
def make_provider(settings: Settings) -> AIProvider | None:
    """Return the configured provider, or ``None`` (basic mode) if AI is off or misconfigured."""
    kind = settings.ai_provider
    if kind == "claude":
        key = settings.anthropic_api_key.get_secret_value()
        if not key:
            log.warning("AI_PROVIDER=claude but ANTHROPIC_API_KEY is empty: running in basic mode")
            return None
        return ClaudeProvider(key, settings.claude_model, settings.claude_effort, settings.ai_timeout_seconds)
    if kind == "openai":
        key = settings.openai_api_key.get_secret_value()
        if not key:
            log.warning("AI_PROVIDER=openai but OPENAI_API_KEY is empty: running in basic mode")
            return None
        return OpenAIProvider(key, settings.openai_model, settings.ai_timeout_seconds)
    return None
