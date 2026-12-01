"""Provider-agnostic LLM layer. Knows nothing about Garmin, SQL, or users.

Neutral message format (what the Coach speaks; adapters translate):
  {"role": "user", "content": str}
  {"role": "assistant", "content": str[, "tool_calls": list[ToolCall]]}
  {"role": "tool", "tool_call_id": str, "content": str}
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel

# The provider choices from_config knows; settings validate against this.
Provider = Literal["anthropic", "openai_compatible", "local"]


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    api_url: str
    model: str
    api_key: str | None = None
    thinking: str | None = None  # "disabled": DeepSeek-style; opt-in only


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict


def tool_parameters(model: type[BaseModel], only: Iterable[str] | None = None) -> dict:
    """A pydantic model's JSON Schema as tool parameters, so a spec change
    reaches the model without editing a copy. Flattened for providers that
    reject $ref: definitions are inlined, Optional[X] collapses to X, and
    pydantic's titles, null defaults and model docstrings are dropped. Field
    descriptions and constraints (enums, min/max, lengths) stay. `only`
    keeps a subset of top-level properties."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})
    flat = _flatten(schema, defs)
    flat.pop("description", None)
    if only is not None:
        keep = list(only)
        flat["properties"] = {k: flat["properties"][k] for k in keep}
        flat["required"] = [k for k in flat.get("required", []) if k in keep]
    if not flat.get("required"):
        flat.pop("required", None)
    return flat


def _flatten(node, defs: dict):
    if isinstance(node, list):
        return [_flatten(item, defs) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        target = defs[node["$ref"].rsplit("/", 1)[-1]]
        inlined = {k: v for k, v in target.items() if k not in ("title", "description")}
        return _flatten(inlined | {k: v for k, v in node.items() if k != "$ref"}, defs)
    if "anyOf" in node:
        branches = [b for b in node["anyOf"] if b != {"type": "null"}]
        if len(branches) == 1:
            rest = {k: v for k, v in node.items() if k != "anyOf"}
            return _flatten(branches[0] | rest, defs)
    out: dict = {}
    for key, value in node.items():
        if key == "title" or (key == "default" and value is None):
            continue
        if key == "properties":
            out[key] = {name: _flatten(prop, defs) for name, prop in value.items()}
        else:
            out[key] = _flatten(value, defs)
    return out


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


def post_json(
    url: str, headers: dict, payload: dict, timeout: float | None = None
) -> dict:
    """timeout=None keeps the client default (120 s). Long-form one-off calls
    (profile generation) pass a larger value; the retry keeps its semantics."""
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            with _client() as client:
                response = client.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=httpx.USE_CLIENT_DEFAULT if timeout is None else timeout,
                )
        except httpx.HTTPError as exc:
            if isinstance(exc, httpx.TimeoutException):
                # A read timeout means the server is still generating, not that
                # the request failed transiently — retrying queues behind the
                # still-running first attempt and times out again too.
                raise LLMError(f"connection failed: {exc}", retryable=True) from exc
            last_error = exc
            continue
        if response.status_code >= 500:
            last_error = LLMError(
                f"{response.status_code}: {response.text[:200]}", retryable=True
            )
            continue
        if response.status_code >= 400:
            raise LLMError(f"{response.status_code}: {response.text[:200]}")
        return response.json()
    if isinstance(last_error, LLMError):
        raise last_error
    raise LLMError(f"connection failed: {last_error}", retryable=True) from last_error


class LLM(Protocol):
    """The seam the Coach talks through. Adapters: anthropic.AnthropicLLM,
    openai_compat.OpenAICompatLLM; tests use a scripted fake. timeout=None
    keeps the HTTP client default; only long one-off calls pass one."""

    def chat(
        self,
        system: str,
        messages: list[dict],
        tools: list[ToolSpec] | None = None,
        max_tokens: int = 4096,
        timeout: float | None = None,
    ) -> LLMReply: ...


def from_config(config: LLMConfig) -> LLM:
    """The provider switch: the one place a provider string picks an adapter."""
    from garmin_dashboard.llm import anthropic, openai_compat

    if config.provider == "anthropic":
        return anthropic.AnthropicLLM(config)
    if config.provider in ("openai_compatible", "local"):
        return openai_compat.OpenAICompatLLM(config)
    raise LLMError(f"Unknown provider {config.provider!r}")
