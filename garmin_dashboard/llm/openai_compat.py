"""OpenAI chat-completions adapter: llama.cpp, Ollama, LM Studio, OpenAI,
OpenRouter. One adapter serves both the 'openai_compatible' and 'local'
provider choices."""

import json

from garmin_dashboard import llm


def _to_openai_messages(system: str, messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for msg in messages:
        if msg["role"] == "assistant" and msg.get("tool_calls"):
            out.append(
                {
                    "role": "assistant",
                    "content": msg["content"] or None,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments or {}),
                            },
                        }
                        for call in msg["tool_calls"]
                    ],
                }
            )
        elif msg["role"] == "tool":
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": msg["tool_call_id"],
                    "content": msg["content"],
                }
            )
        else:
            out.append({"role": msg["role"], "content": msg["content"]})
    return out


def _parse_tool_calls(raw: list[dict]) -> list[llm.ToolCall]:
    calls = []
    for item in raw:
        fn = item.get("function", {})
        try:
            arguments = json.loads(fn.get("arguments", ""))
            if not isinstance(arguments, dict):
                arguments = None
        except ValueError, TypeError:
            # Small local models emit malformed JSON or null arguments; a tool
            # failure fed back to the model, never a crash.
            arguments = None
        calls.append(
            llm.ToolCall(
                id=item.get("id", ""), name=fn.get("name", ""), arguments=arguments
            )
        )
    return calls


_STOP = {"tool_calls": "tool_use", "length": "length"}


def chat(
    config: llm.LLMConfig,
    system: str,
    messages: list[dict],
    tools: list[llm.ToolSpec] | None,
    max_tokens: int,
    timeout: float | None = None,
) -> llm.LLMReply:
    payload: dict = {
        "model": config.model,
        "max_tokens": max_tokens,
        "messages": _to_openai_messages(system, messages),
    }
    if tools:
        payload["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in tools
        ]
    if config.thinking == "disabled":
        payload["thinking"] = {"type": "disabled"}
    headers = {}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"
    url = config.api_url.rstrip("/") + "/chat/completions"
    data = llm.post_json(url, headers, payload, timeout=timeout)
    message = data["choices"][0]["message"]
    finish = data["choices"][0].get("finish_reason", "stop")
    tool_calls = _parse_tool_calls(message.get("tool_calls") or [])
    return llm.LLMReply(
        text=message.get("content") or "",
        tool_calls=tool_calls,
        stop="tool_use" if tool_calls else _STOP.get(finish, "end"),
    )
