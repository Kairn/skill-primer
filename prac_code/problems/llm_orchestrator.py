#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///

"""
A single-turn LLM orchestrator that runs a loop between an LLM and tools until a final answer is produced.

Core requirements:
- Orchestrate a loop between an LLM and a set of tools to completion.
- Handle transient errors from the LLM and tools with retries.
- Respect the configuration parameters such as max_steps and max_tool_output_chars.

Stretch goals:
- Detect and stop on repeated identical tool calls (loop detection).
- Support concurrent runs with fault isolation.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol


# ---------- Scaffolding ----------
class TransientError(Exception):
    """A temporary failure. Retrying the same operation may succeed."""


class LLMRateLimitError(TransientError):
    """Raised by the LLM client when it is rate limited."""


class TransientToolError(TransientError):
    """Raised by a tool for a temporary failure (e.g. upstream timeout)."""


@dataclass(frozen=True)
class ToolCall:
    name: str
    argument: str


@dataclass(frozen=True)
class ToolResult:
    call: ToolCall
    output: str
    is_error: bool = False


@dataclass(frozen=True)
class LLMResponse:
    text: str | None = None
    tool_calls: list[ToolCall] = field(
        default_factory=list
    )  # non-empty => run these, then ask again


@dataclass(frozen=True)
class AgentConfig:
    max_steps: int = 10  # max number of successful LLM calls per run
    max_retries: int = 3  # retries AFTER the first attempt
    max_tool_output_chars: int = 2000  # longer tool output must be truncated
    max_identical_calls: int | None = None  # loop detection (bonus); None = disabled


class StopReason(Enum):
    COMPLETED = "completed"
    MAX_STEPS = "max_steps"
    LLM_ERROR = "llm_error"
    LOOP_DETECTED = "loop_detected"


@dataclass(frozen=True)
class RunResult:
    final_text: str | None  # None unless stop_reason is COMPLETED
    stop_reason: StopReason
    llm_calls: int  # LLM calls that returned successfully only
    tool_calls: int  # tool calls executed (including retries)
    tool_errors: int  # how many of those ended in error (unknown tool, exception, retries exhausted)


ToolFn = Callable[[str], Awaitable[str]]
ToolRegistry = dict[str, ToolFn]


class LLMClient(Protocol):
    async def complete(
        self, prompt: str, tool_results: list[ToolResult]
    ) -> LLMResponse: ...


# ---------- Implementation ----------
import random
from typing import ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")


class RetryExhaustion(Exception):
    """Exhausted all retries."""


class RetryError(Exception):
    """Error from retry wrapper."""

    def __init__(self, cause: Exception):
        self.cause = cause


async def retry_async[R](
    func: Callable[P, Awaitable[R]],
    *args: P.args,
    max_retries: int = 1,
    delay: float = 1.0,
    **kwargs: P.kwargs,
) -> R:
    max_attempts: int = 1 + max_retries
    for attempt in range(1, max_attempts + 1):
        try:
            result: R = await func(*args, **kwargs)
            return result
        except TransientError:
            if attempt >= max_attempts:
                raise RetryError(RetryExhaustion())
            max_delay: float = 2 ** (attempt - 1) * delay
            await asyncio.sleep(random.uniform(delay, max_delay))
        except Exception as e:
            raise RetryError(e)


async def call_tool(
    tools: ToolRegistry,
    tc: ToolCall,
    max_retries: int = 1,
    max_tool_output_chars: int = 2000,
) -> ToolResult:
    if not tools or tc.name not in tools:
        return ToolResult(call=tc, output="no_such_tool", is_error=True)
    tool_output: str
    try:
        tool_output = await retry_async(
            tools[tc.name], tc.argument, max_retries=max_retries
        )
    except RetryError as e:
        return ToolResult(call=tc, output=str(e.cause), is_error=True)
    return ToolResult(
        call=tc, output=tool_output[:max_tool_output_chars], is_error=False
    )


async def run_agent(
    llm: LLMClient,
    tools: ToolRegistry,
    prompt: str,
    config: AgentConfig | None = None,
) -> RunResult:
    """
    Run the agent loop once, from `prompt` to a final answer. Must NOT raise for LLM or tool failures.
    """
    config = config or AgentConfig()

    step: int = 0
    llm_calls: int = 0
    tool_calls: int = 0
    tool_errors: int = 0
    tool_repeats: dict[ToolCall, int] = {}
    tool_results: list[ToolResult] = []
    llm_resp: LLMResponse | None = None

    while True:
        step += 1

        try:
            llm_resp = await retry_async(
                llm.complete, prompt, tool_results, max_retries=config.max_retries
            )
            llm_calls += 1
        except Exception:
            return RunResult(
                final_text=None,
                stop_reason=StopReason.LLM_ERROR,
                llm_calls=llm_calls,
                tool_calls=tool_calls,
                tool_errors=tool_errors,
            )

        if step >= config.max_steps and llm_resp.tool_calls:
            return RunResult(
                final_text=None,
                stop_reason=StopReason.MAX_STEPS,
                llm_calls=llm_calls,
                tool_calls=tool_calls,
                tool_errors=tool_errors,
            )
        elif not llm_resp.tool_calls:
            return RunResult(
                final_text=llm_resp.text,
                stop_reason=StopReason.COMPLETED,
                llm_calls=llm_calls,
                tool_calls=tool_calls,
                tool_errors=tool_errors,
            )

        for tc in llm_resp.tool_calls:
            tool_repeats[tc] = tool_repeats.get(tc, 0) + 1
            if (
                config.max_identical_calls is not None
                and tool_repeats[tc] > config.max_identical_calls
            ):
                return RunResult(
                    final_text=None,
                    stop_reason=StopReason.LOOP_DETECTED,
                    llm_calls=llm_calls,
                    tool_calls=tool_calls,
                    tool_errors=tool_errors,
                )

            tool_result = await call_tool(
                tools,
                tc,
                max_retries=config.max_retries,
                max_tool_output_chars=config.max_tool_output_chars,
            )
            tool_results.append(tool_result)
            tool_calls += 1
            if tool_result.is_error:
                tool_errors += 1


# ---------- Testing ----------
import unittest


class ScriptedLLM:
    """Fake LLM that replays a fixed script, one item per `complete` attempt."""

    def __init__(self, script: list[LLMResponse | Exception]):
        self._script = list(script)
        self.calls: list[list[ToolResult]] = []

    async def complete(
        self, prompt: str, tool_results: list[ToolResult]
    ) -> LLMResponse:
        await asyncio.sleep(0)  # yield to the event loop, like a real network call
        self.calls.append(list(tool_results))
        if not self._script:
            raise RuntimeError("ScriptedLLM script exhausted")
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def reply(text: str) -> LLMResponse:
    """Script helper: the model gives a final answer."""
    return LLMResponse(text=text)


def use_tools(*calls: tuple[str, str]) -> LLMResponse:
    """Script helper: the model requests tool calls, each given as (tool_name, argument)."""
    return LLMResponse(
        tool_calls=[ToolCall(name, argument) for name, argument in calls]
    )


class FlakyTool:
    """Tool that raises TransientToolError `fail_times` times, then succeeds.
    `self.attempts` counts how many times it was invoked."""

    def __init__(self, fail_times: int, result: str = "ok"):
        self.fail_times = fail_times
        self.result = result
        self.attempts = 0

    async def __call__(self, argument: str) -> str:
        await asyncio.sleep(0)
        self.attempts += 1
        if self.attempts <= self.fail_times:
            raise TransientToolError("temporarily unavailable")
        return self.result


_ORDERS = {"A1": "widget x2", "B2": "gadget x1"}
_STOCK = {"widget": 5, "gadget": 0}


async def _lookup_order(order_id: str) -> str:
    await asyncio.sleep(0)
    if order_id not in _ORDERS:
        raise LookupError(f"order {order_id} not found")
    return _ORDERS[order_id]


async def _check_inventory(item: str) -> str:
    await asyncio.sleep(0)
    return f"{item}: {_STOCK.get(item, 0)} in stock"


def default_tools() -> ToolRegistry:
    """A fresh registry with two simple deterministic tools."""
    return {"lookup_order": _lookup_order, "check_inventory": _check_inventory}


class TestCoreLoop(unittest.IsolatedAsyncioTestCase):
    """Happy path: tools run, results flow back to the model."""

    async def test_chained_tool_calls_then_final_answer(self):
        llm = ScriptedLLM(
            [
                use_tools(("lookup_order", "A1")),
                use_tools(("check_inventory", "widget")),
                reply("Order A1 is widget x2 and we have 5 in stock."),
            ]
        )
        result = await run_agent(
            llm, default_tools(), "What is the status of order A1?"
        )

        self.assertEqual(result.stop_reason, StopReason.COMPLETED)
        self.assertEqual(
            result.final_text, "Order A1 is widget x2 and we have 5 in stock."
        )
        self.assertEqual(
            (result.llm_calls, result.tool_calls, result.tool_errors), (3, 2, 0)
        )
        self.assertEqual(len(llm.calls), 3)
        self.assertEqual([r.output for r in llm.calls[0]], [])
        self.assertEqual([r.output for r in llm.calls[1]], ["widget x2"])
        self.assertEqual(
            [r.output for r in llm.calls[2]], ["widget x2", "widget: 5 in stock"]
        )
        self.assertEqual(llm.calls[2][1].call, ToolCall("check_inventory", "widget"))

    async def test_multiple_tool_calls_in_one_turn_keep_call_order(self):
        async def slow(argument):
            for _ in range(5):
                await asyncio.sleep(0)
            return "slow-result"

        async def fast(argument):
            return "fast-result"

        llm = ScriptedLLM([use_tools(("slow", ""), ("fast", "")), reply("done")])
        result = await run_agent(llm, {"slow": slow, "fast": fast}, "go")

        self.assertEqual(result.stop_reason, StopReason.COMPLETED)
        self.assertEqual(result.tool_calls, 2)
        self.assertEqual(
            [r.output for r in llm.calls[1]], ["slow-result", "fast-result"]
        )
        self.assertEqual([r.call.name for r in llm.calls[1]], ["slow", "fast"])

    async def test_max_steps(self):
        llm = ScriptedLLM([use_tools(("lookup_order", "A1")) for _ in range(10)])
        result = await run_agent(llm, default_tools(), "go", AgentConfig(max_steps=3))

        self.assertEqual(result.stop_reason, StopReason.MAX_STEPS)
        self.assertIsNone(result.final_text)
        self.assertEqual(result.llm_calls, 3)
        self.assertEqual(len(llm.calls), 3)


class TestRobustness(unittest.IsolatedAsyncioTestCase):
    """Error paths and retries."""

    async def test_unknown_tool_and_tool_exception_become_error_results(self):
        attempts = []

        async def broken(argument):
            attempts.append(argument)
            raise ValueError("kaboom")

        llm = ScriptedLLM(
            [
                use_tools(("no_such_tool", "x"), ("broken", "y")),
                reply("Sorry, those tools failed."),
            ]
        )
        result = await run_agent(llm, {"broken": broken}, "go")

        self.assertEqual(result.stop_reason, StopReason.COMPLETED)
        self.assertEqual((result.tool_calls, result.tool_errors), (2, 2))
        seen = llm.calls[1]
        self.assertTrue(all(r.is_error for r in seen))
        self.assertIn("no_such_tool", seen[0].output)
        self.assertIn("kaboom", seen[1].output)
        self.assertEqual(len(attempts), 1)

    async def test_transient_tool_error_is_retried(self):
        flaky = FlakyTool(fail_times=2, result="found it")
        llm = ScriptedLLM([use_tools(("search", "q")), reply("ok")])
        result = await run_agent(
            llm, {"search": flaky}, "go", AgentConfig(max_retries=3)
        )

        self.assertEqual(result.stop_reason, StopReason.COMPLETED)
        self.assertEqual(flaky.attempts, 3)
        self.assertEqual((result.tool_calls, result.tool_errors), (1, 0))
        self.assertFalse(llm.calls[1][0].is_error)
        self.assertEqual(llm.calls[1][0].output, "found it")

    async def test_tool_retries_exhausted_returns_error_to_model(self):
        flaky = FlakyTool(fail_times=99)
        llm = ScriptedLLM([use_tools(("search", "q")), reply("The search is down.")])
        result = await run_agent(
            llm, {"search": flaky}, "go", AgentConfig(max_retries=2)
        )

        self.assertEqual(result.stop_reason, StopReason.COMPLETED)
        self.assertEqual(flaky.attempts, 3)  # 1 attempt + 2 retries
        self.assertEqual((result.tool_calls, result.tool_errors), (1, 1))
        self.assertTrue(llm.calls[1][0].is_error)

    async def test_llm_rate_limit_is_retried(self):
        llm = ScriptedLLM([LLMRateLimitError(), LLMRateLimitError(), reply("hello")])
        result = await run_agent(llm, default_tools(), "hi", AgentConfig(max_retries=3))

        self.assertEqual(result.stop_reason, StopReason.COMPLETED)
        self.assertEqual(result.final_text, "hello")
        self.assertEqual(result.llm_calls, 1)
        self.assertEqual(len(llm.calls), 3)

    async def test_llm_failure_returns_llm_error_without_raising(self):
        with self.subTest("permanent error: no retry"):
            llm = ScriptedLLM([ValueError("bad request")])
            result = await run_agent(llm, default_tools(), "hi")
            self.assertEqual(result.stop_reason, StopReason.LLM_ERROR)
            self.assertIsNone(result.final_text)
            self.assertEqual(len(llm.calls), 1)

        with self.subTest("rate limit never clears: retries exhausted"):
            llm = ScriptedLLM([LLMRateLimitError() for _ in range(10)])
            result = await run_agent(
                llm, default_tools(), "hi", AgentConfig(max_retries=2)
            )
            self.assertEqual(result.stop_reason, StopReason.LLM_ERROR)
            self.assertEqual(result.llm_calls, 0)
            self.assertEqual(len(llm.calls), 3)  # 1 attempt + 2 retries

    async def test_oversized_tool_output_is_truncated(self):
        async def big(argument):
            return "x" * 10_000

        llm = ScriptedLLM([use_tools(("big", "")), reply("ok")])
        await run_agent(llm, {"big": big}, "go", AgentConfig(max_tool_output_chars=100))

        output = llm.calls[1][0].output
        self.assertTrue(output.startswith("x" * 100))
        self.assertLess(len(output), 200)  # truncated (a short marker is allowed)


class TestConcurrency(unittest.IsolatedAsyncioTestCase):
    """Bonus: Many independent runs in one process; failures must stay isolated."""

    async def test_concurrent_runs_are_independent(self):
        async def echo(argument):
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            return argument

        tools = {**default_tools(), "echo": echo}
        config = AgentConfig()

        good_llms = [
            ScriptedLLM([use_tools(("echo", f"v{i}")), reply(f"answer-{i}")])
            for i in range(5)
        ]
        broken_llm = ScriptedLLM([ValueError("boom")])
        bad_tool_llm = ScriptedLLM(
            [use_tools(("lookup_order", "ZZZ")), reply("recovered")]
        )

        results = await asyncio.gather(
            *[
                run_agent(llm, tools, f"prompt-{i}", config)
                for i, llm in enumerate(good_llms)
            ],
            run_agent(broken_llm, tools, "prompt-broken", config),
            run_agent(bad_tool_llm, tools, "prompt-bad-tool", config),
        )

        for i in range(5):
            self.assertEqual(results[i].stop_reason, StopReason.COMPLETED)
            self.assertEqual(results[i].final_text, f"answer-{i}")
            self.assertEqual(results[i].tool_calls, 1)
            self.assertEqual([r.output for r in good_llms[i].calls[1]], [f"v{i}"])
        self.assertEqual(results[5].stop_reason, StopReason.LLM_ERROR)
        self.assertEqual(results[6].stop_reason, StopReason.COMPLETED)
        self.assertEqual(results[6].final_text, "recovered")
        self.assertEqual((results[6].tool_calls, results[6].tool_errors), (1, 1))


class TestLoopDetection(unittest.IsolatedAsyncioTestCase):
    """Bonus: stop when the model keeps repeating the same tool call."""

    async def test_repeated_identical_call_is_detected(self):
        executed = []

        async def search(argument):
            executed.append(argument)
            return "nothing useful"

        llm = ScriptedLLM(
            [
                use_tools(("search", "cats")),
                use_tools(("search", "dogs")),
                use_tools(("search", "cats")),
                use_tools(("search", "cats")),
                use_tools(("search", "cats")),
            ]
        )
        result = await run_agent(
            llm, {"search": search}, "go", AgentConfig(max_identical_calls=2)
        )

        self.assertEqual(result.stop_reason, StopReason.LOOP_DETECTED)
        self.assertIsNone(result.final_text)
        self.assertEqual(executed, ["cats", "dogs", "cats"])
        self.assertEqual(result.llm_calls, 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
