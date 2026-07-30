"""OpenAI-compatible adapter stub — implemented in Task 3."""

from garmin_dashboard.llm import LLMConfig, LLMError, LLMReply, ToolSpec


def chat(
    config: LLMConfig,
    system: str,
    messages: list[dict],
    tools: list[ToolSpec] | None = None,
    max_tokens: int = 4096,
) -> LLMReply:
    raise LLMError("OpenAI-compatible adapter not yet implemented")
