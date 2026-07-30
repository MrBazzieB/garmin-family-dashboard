"""Provider-agnostic LLM layer. Knows nothing about Garmin, SQL, or users.

Neutral message format (what coach.py speaks; adapters translate):
  {"role": "user", "content": str}
  {"role": "assistant", "content": str[, "tool_calls": list[ToolCall]]}
  {"role": "tool", "tool_call_id": str, "content": str}
"""

from dataclasses import dataclass, field

import httpx


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    api_url: str
    model: str
    api_key: str | None = None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict | None  # None: the model emitted malformed JSON


@dataclass(frozen=True)
class LLMReply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop: str = "end"


class LLMError(Exception):
    """Adapter failure. retryable=True for transient transport/5xx errors."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def _client() -> httpx.Client:
    """Test seam: adapters must create clients here, never directly."""
    return httpx.Client(timeout=120)


def chat(
    config: LLMConfig,
    system: str,
    messages: list[dict],
    tools: list[ToolSpec] | None = None,
    max_tokens: int = 4096,
) -> LLMReply:
    from garmin_dashboard.llm import anthropic, openai_compat

    if config.provider == "anthropic":
        return anthropic.chat(config, system, messages, tools, max_tokens)
    if config.provider in ("openai_compatible", "local"):
        return openai_compat.chat(config, system, messages, tools, max_tokens)
    raise LLMError(f"Unknown provider {config.provider!r}")
