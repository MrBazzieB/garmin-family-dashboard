"""ScriptedLLM: the test adapter behind the llm.LLM seam.

It replays a script of steps — an LLMReply, an exception to raise, or a
callable taking the Call and returning a reply — and records every call, so
tests assert on what the Coach sent rather than hand-writing a fake per test.
"""

from collections.abc import Callable
from dataclasses import dataclass

from garmin_dashboard import llm


@dataclass(frozen=True)
class Call:
    system: str
    messages: list[dict]
    tools: list[llm.ToolSpec] | None
    max_tokens: int
    timeout: float | None = None

    @property
    def last(self) -> dict:
        return self.messages[-1]


Step = llm.LLMReply | Exception | Callable[[Call], llm.LLMReply]


class ScriptedLLM:
    def __init__(self, *steps: Step, repeat_last: bool = False) -> None:
        """repeat_last: keep replaying the final step instead of failing when
        the script runs out (for bounded-loop tests)."""
        self._steps = list(steps)
        self._repeat_last = repeat_last
        self.calls: list[Call] = []

    def chat(
        self,
        system: str,
        messages: list[dict],
        tools: list[llm.ToolSpec] | None = None,
        max_tokens: int = 4096,
        timeout: float | None = None,
    ) -> llm.LLMReply:
        # Snapshot the messages: the tool loop keeps appending to its list.
        call = Call(system, [dict(m) for m in messages], tools, max_tokens, timeout)
        self.calls.append(call)
        if not self._steps:
            raise AssertionError(
                f"ScriptedLLM ran out of steps at call {len(self.calls)}"
            )
        step = (
            self._steps[0]
            if self._repeat_last and len(self._steps) == 1
            else self._steps.pop(0)
        )
        if isinstance(step, Exception):
            raise step
        if callable(step):
            return step(call)
        return step


def text(content: str, stop: str = "end") -> llm.LLMReply:
    return llm.LLMReply(text=content, stop=stop)


def tool_call(name: str, arguments: dict | None, call_id: str = "t1") -> llm.LLMReply:
    return llm.LLMReply(
        text="",
        tool_calls=[llm.ToolCall(id=call_id, name=name, arguments=arguments)],
        stop="tool_use",
    )
