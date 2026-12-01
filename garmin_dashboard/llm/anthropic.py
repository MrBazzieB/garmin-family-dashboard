"""Anthropic Messages API adapter. Native shape, not OpenAI-compatible:
top-level system, content blocks, input_schema tools, tool_result blocks."""

from dataclasses import dataclass

from garmin_dashboard import llm

_STOP = {"tool_use": "tool_use", "refusal": "refusal", "max_tokens": "length"}


def _to_anthropic_messages(messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    for msg in messages:
        if msg["role"] == "assistant" and msg.get("tool_calls"):
            blocks: list[dict] = []
            if msg["content"]:
                blocks.append({"type": "text", "text": msg["content"]})
            for call in msg["tool_calls"]:
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call.id,
                        "name": call.name,
                        "input": call.arguments or {},
                    }
                )
            out.append({"role": "assistant", "content": blocks})
        elif msg["role"] == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": msg["tool_call_id"],
                "content": msg["content"],
            }
            # All tool_results for one assistant turn must share one user message.
            if (
                out
                and out[-1]["role"] == "user"
                and isinstance(out[-1]["content"], list)
            ):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        else:
            out.append({"role": msg["role"], "content": msg["content"]})
    return out


@dataclass(frozen=True)
class AnthropicLLM:
    """Anthropic Messages API."""

    config: llm.LLMConfig

    def chat(
        self,
        system: str,
        messages: list[dict],
        tools: list[llm.ToolSpec] | None = None,
        max_tokens: int = 4096,
        timeout: float | None = None,
    ) -> llm.LLMReply:
        payload: dict = {
            "model": self.config.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": _to_anthropic_messages(messages),
        }
        if tools:
            payload["tools"] = [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.parameters,
                }
                for t in tools
            ]
        headers = {
            "x-api-key": self.config.api_key or "",
            "anthropic-version": "2023-06-01",
        }
        url = self.config.api_url.rstrip("/") + "/v1/messages"
        data = llm.post_json(url, headers, payload, timeout=timeout)
        text_parts: list[str] = []
        tool_calls: list[llm.ToolCall] = []
        for block in data.get("content", []):
            if block.get("type") == "text":
                text_parts.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                arguments = block.get("input")
                tool_calls.append(
                    llm.ToolCall(
                        id=block.get("id", ""),
                        name=block.get("name", ""),
                        arguments=arguments if isinstance(arguments, dict) else None,
                    )
                )
        stop = _STOP.get(data.get("stop_reason", ""), "end")
        return llm.LLMReply(
            text="".join(text_parts),
            # As in openai_compat: no tool call from a refused reply runs.
            tool_calls=[] if stop == "refusal" else tool_calls,
            stop=stop,
        )
