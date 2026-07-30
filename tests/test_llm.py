"""LLM adapter tests. All HTTP is stubbed via llm._client() + MockTransport."""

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
        llm.chat(config, "sys", [{"role": "user", "content": "hi"}])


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
    reply = llm.chat(_oai_config(), "sys", [{"role": "user", "content": "hi"}])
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
    reply = llm.chat(_oai_config(), "sys", [{"role": "user", "content": "hi"}], tools)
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
    reply2 = llm.chat(_oai_config(), "sys", messages, tools)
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
    reply = llm.chat(_oai_config(), "s", [{"role": "user", "content": "x"}])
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
    reply = llm.chat(_oai_config(), "s", [{"role": "user", "content": "x"}])
    assert reply.tool_calls[0].arguments is None


def test_openai_4xx_raises_nonretryable(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(401, json={"error": "bad key"}))
    with pytest.raises(llm.LLMError) as exc:
        llm.chat(_oai_config(), "s", [{"role": "user", "content": "x"}])
    assert not exc.value.retryable
    assert "401" in str(exc.value)


def test_openai_5xx_retries_once_then_raises_retryable(monkeypatch):
    n = {"count": 0}

    def handler(request):
        n["count"] += 1
        return httpx.Response(500, text="boom")

    _mock(monkeypatch, handler)
    with pytest.raises(llm.LLMError) as exc:
        llm.chat(_oai_config(), "s", [{"role": "user", "content": "x"}])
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
    reply = llm.chat(_oai_config(), "s", [{"role": "user", "content": "x"}])
    assert reply.stop == "length"
