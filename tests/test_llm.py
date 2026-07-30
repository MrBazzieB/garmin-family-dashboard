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
