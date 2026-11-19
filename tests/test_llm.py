"""LLM adapter tests. All HTTP is stubbed via llm._client() + MockTransport."""

import json

import httpx
import pytest

from garmin_dashboard import llm


def _mock(monkeypatch, handler):
    monkeypatch.setattr(
        llm, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_chat_rejects_unknown_provider():
    config = llm.LLMConfig(provider="nope", api_url="http://x", model="m")
    with pytest.raises(llm.LLMError):
        llm.from_config(config).chat("sys", [{"role": "user", "content": "hi"}])


def _oai_config():
    return llm.LLMConfig(provider="local", api_url="http://llm.test/v1", model="gemma")


def test_openai_plain_text_roundtrip(monkeypatch):
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        import json

        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}]
            },
        )

    _mock(monkeypatch, handler)
    reply = llm.from_config(_oai_config()).chat(
        "sys", [{"role": "user", "content": "hi"}]
    )
    assert reply.text == "hello"
    assert reply.stop == "end"
    assert reply.tool_calls == []
    assert captured["url"] == "http://llm.test/v1/chat/completions"
    assert captured["auth"] is None  # no key -> no header (llama.cpp)
    assert captured["body"]["messages"][0] == {"role": "system", "content": "sys"}


def test_openai_tool_call_and_result_conversion(monkeypatch):
    import json

    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "c1",
                                        "type": "function",
                                        "function": {
                                            "name": "get_metric_series",
                                            "arguments": '{"metric": "steps"}',
                                        },
                                    }
                                ],
                            },
                            "finish_reason": "tool_calls",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "done"}, "finish_reason": "stop"}]
            },
        )

    _mock(monkeypatch, handler)
    tools = [
        llm.ToolSpec("get_metric_series", "d", {"type": "object", "properties": {}})
    ]
    reply = llm.from_config(_oai_config()).chat(
        "sys", [{"role": "user", "content": "hi"}], tools
    )
    assert reply.stop == "tool_use"
    call = reply.tool_calls[0]
    assert (call.id, call.name, call.arguments) == (
        "c1",
        "get_metric_series",
        {"metric": "steps"},
    )
    # feed the result back through the neutral format
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "", "tool_calls": reply.tool_calls},
        {"role": "tool", "tool_call_id": "c1", "content": '{"points": []}'},
    ]
    reply2 = llm.from_config(_oai_config()).chat("sys", messages, tools)
    assert reply2.text == "done"
    sent = calls[1]["messages"]
    assert sent[-1] == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": '{"points": []}',
    }
    assert sent[-2]["tool_calls"][0]["function"]["name"] == "get_metric_series"
    assert calls[0]["tools"][0]["function"]["name"] == "get_metric_series"


def test_openai_malformed_tool_arguments_become_none(monkeypatch):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "c1",
                                    "type": "function",
                                    "function": {"name": "t", "arguments": "{not json"},
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            },
        )

    _mock(monkeypatch, handler)
    reply = llm.from_config(_oai_config()).chat("s", [{"role": "user", "content": "x"}])
    assert reply.tool_calls[0].arguments is None


def test_openai_null_tool_arguments_become_none(monkeypatch):
    # Regression: json.loads(None) raises TypeError, not ValueError.
    # Ensures "arguments": null from a model never crashes the adapter.
    def handler(request):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "c1",
                                    "type": "function",
                                    "function": {"name": "t", "arguments": None},
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            },
        )

    _mock(monkeypatch, handler)
    reply = llm.from_config(_oai_config()).chat("s", [{"role": "user", "content": "x"}])
    assert reply.tool_calls[0].arguments is None


def test_openai_4xx_raises_nonretryable(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(401, json={"error": "bad key"}))
    with pytest.raises(llm.LLMError) as exc:
        llm.from_config(_oai_config()).chat("s", [{"role": "user", "content": "x"}])
    assert not exc.value.retryable
    assert "401" in str(exc.value)


def test_openai_5xx_retries_once_then_raises_retryable(monkeypatch):
    n = {"count": 0}

    def handler(request):
        n["count"] += 1
        return httpx.Response(500, text="boom")

    _mock(monkeypatch, handler)
    with pytest.raises(llm.LLMError) as exc:
        llm.from_config(_oai_config()).chat("s", [{"role": "user", "content": "x"}])
    assert n["count"] == 2
    assert exc.value.retryable


def test_openai_length_stop(monkeypatch):
    _mock(
        monkeypatch,
        lambda r: httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "tru"}, "finish_reason": "length"}]
            },
        ),
    )
    reply = llm.from_config(_oai_config()).chat("s", [{"role": "user", "content": "x"}])
    assert reply.stop == "length"


@pytest.mark.parametrize(
    "choice",
    [
        {"message": {"content": None}, "finish_reason": "content_filter"},
        {
            "message": {"content": None, "refusal": "I can't help with that."},
            "finish_reason": "stop",
        },
        {
            "message": {
                "content": None,
                "refusal": "No.",
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "propose_goal", "arguments": "{}"},
                    }
                ],
            },
            "finish_reason": "tool_calls",
        },
    ],
    ids=["content_filter", "refusal_field", "refusal_with_tool_calls"],
)
def test_openai_refusals_normalize_to_refusal_stop(monkeypatch, choice):
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"choices": [choice]}))
    reply = llm.from_config(_oai_config()).chat("s", [{"role": "user", "content": "x"}])
    assert (reply.stop, reply.text, reply.tool_calls) == ("refusal", "", [])


def _anthropic_config():
    return llm.LLMConfig(
        provider="anthropic",
        api_url="https://api.test",
        model="claude-opus-5",
        api_key="sk-test",
    )


def test_anthropic_plain_text_roundtrip(monkeypatch):
    import json

    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["key"] = request.headers.get("x-api-key")
        captured["version"] = request.headers.get("anthropic-version")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "hello"}],
                "stop_reason": "end_turn",
            },
        )

    _mock(monkeypatch, handler)
    reply = llm.from_config(_anthropic_config()).chat(
        "sys", [{"role": "user", "content": "hi"}]
    )
    assert reply.text == "hello"
    assert reply.stop == "end"
    assert captured["url"] == "https://api.test/v1/messages"
    assert captured["key"] == "sk-test"
    assert captured["version"] == "2023-06-01"
    assert captured["body"]["system"] == "sys"
    for banned in ("temperature", "top_p", "top_k"):
        assert banned not in captured["body"]


def test_anthropic_tool_use_roundtrip(monkeypatch):
    import json

    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    "content": [
                        {"type": "text", "text": "checking"},
                        {
                            "type": "tool_use",
                            "id": "tu1",
                            "name": "get_metric_series",
                            "input": {"metric": "steps"},
                        },
                    ],
                    "stop_reason": "tool_use",
                },
            )
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "done"}],
                "stop_reason": "end_turn",
            },
        )

    _mock(monkeypatch, handler)
    tools = [
        llm.ToolSpec("get_metric_series", "d", {"type": "object", "properties": {}})
    ]
    config = _anthropic_config()
    reply = llm.from_config(config).chat(
        "sys", [{"role": "user", "content": "hi"}], tools
    )
    assert reply.stop == "tool_use"
    assert reply.tool_calls[0].arguments == {"metric": "steps"}
    assert calls[0]["tools"][0]["input_schema"] == {"type": "object", "properties": {}}

    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "checking", "tool_calls": reply.tool_calls},
        {"role": "tool", "tool_call_id": "tu1", "content": '{"points": []}'},
    ]
    reply2 = llm.from_config(config).chat("sys", messages, tools)
    assert reply2.text == "done"
    sent = calls[1]["messages"]
    # assistant turn echoes text + tool_use blocks; tool results ride a user turn
    assert sent[1]["role"] == "assistant"
    assert {b["type"] for b in sent[1]["content"]} == {"text", "tool_use"}
    assert sent[2]["role"] == "user"
    assert sent[2]["content"][0] == {
        "type": "tool_result",
        "tool_use_id": "tu1",
        "content": '{"points": []}',
    }


def test_anthropic_consecutive_tool_results_merged_into_one_user_message(monkeypatch):
    """Two consecutive tool messages must become one user message with two
    tool_result blocks — Anthropic rejects multiple user turns in a row."""
    import json

    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "ok"}],
                "stop_reason": "end_turn",
            },
        )

    _mock(monkeypatch, handler)
    tool_calls = [
        llm.ToolCall(id="tu1", name="get_metric_series", arguments={"metric": "steps"}),
        llm.ToolCall(id="tu2", name="get_metric_series", arguments={"metric": "sleep"}),
    ]
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "checking", "tool_calls": tool_calls},
        {"role": "tool", "tool_call_id": "tu1", "content": '{"points": [1]}'},
        {"role": "tool", "tool_call_id": "tu2", "content": '{"points": [2]}'},
    ]
    llm.from_config(_anthropic_config()).chat("sys", messages)
    sent = captured["body"]["messages"]
    # assistant block at index 1, then exactly ONE user message with both results
    assert sent[1]["role"] == "assistant"
    assert sent[2]["role"] == "user"
    assert len(sent) == 3  # user, assistant, one merged user — no extra user turn
    result_blocks = sent[2]["content"]
    assert len(result_blocks) == 2
    assert [b["tool_use_id"] for b in result_blocks] == ["tu1", "tu2"]
    assert all(b["type"] == "tool_result" for b in result_blocks)


def test_anthropic_refusal_stop(monkeypatch):
    _mock(
        monkeypatch,
        lambda r: httpx.Response(200, json={"content": [], "stop_reason": "refusal"}),
    )
    reply = llm.from_config(_anthropic_config()).chat(
        "s", [{"role": "user", "content": "x"}]
    )
    assert reply.stop == "refusal"


def test_anthropic_refusal_drops_tool_calls(monkeypatch):
    _mock(
        monkeypatch,
        lambda r: httpx.Response(
            200,
            json={
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "propose_goal",
                        "input": {},
                    }
                ],
                "stop_reason": "refusal",
            },
        ),
    )
    reply = llm.from_config(_anthropic_config()).chat(
        "s", [{"role": "user", "content": "x"}]
    )
    assert (reply.stop, reply.tool_calls) == ("refusal", [])


def test_anthropic_max_tokens_stop(monkeypatch):
    _mock(
        monkeypatch,
        lambda r: httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "tr"}],
                "stop_reason": "max_tokens",
            },
        ),
    )
    reply = llm.from_config(_anthropic_config()).chat(
        "s", [{"role": "user", "content": "x"}]
    )
    assert reply.stop == "length"


def test_tool_parameters_flattens_a_pydantic_schema():
    from typing import Literal

    from pydantic import BaseModel, Field

    class Inner(BaseModel):
        """Docstrings are for developers, not the model."""

        kind: Literal["a", "b"]

    class Outer(BaseModel):
        title: str = Field(description="A property literally named title.")
        inner: Inner = Field(description="Nested.")
        items: list[Inner] = Field(max_length=3)
        note: str | None = None

    schema = llm.tool_parameters(Outer)
    text = json.dumps(schema)
    assert "$ref" not in text and "$defs" not in text and "anyOf" not in text
    assert "Docstrings" not in text
    assert schema["properties"]["title"] == {
        "description": "A property literally named title.",
        "type": "string",
    }
    assert schema["properties"]["inner"]["properties"]["kind"]["enum"] == ["a", "b"]
    assert schema["properties"]["inner"]["description"] == "Nested."
    assert schema["properties"]["items"]["maxItems"] == 3
    assert schema["properties"]["note"] == {"type": "string"}
    assert schema["required"] == ["title", "inner", "items"]

    subset = llm.tool_parameters(Outer, only=["note"])
    assert list(subset["properties"]) == ["note"]
    assert "required" not in subset
