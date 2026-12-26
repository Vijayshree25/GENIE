"""Lightweight latency instrumentation shared by the agent, API and MCP layers.

Timings are collected as named millisecond buckets on a per-request object. The
object is cheap (a dict of floats) and is streamed to the browser in the final
SSE ``done`` event so latency can be measured end to end without a profiler.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator


class Timings:
    """Collects named durations (in milliseconds) for one agent request."""

    __slots__ = ("_marks", "_started")

    def __init__(self) -> None:
        self._started = time.perf_counter()
        self._marks: dict[str, float] = {}

    def add(self, name: str, seconds: float) -> None:
        """Accumulate a duration: repeated marks with the same name are summed."""
        self._marks[name] = self._marks.get(name, 0.0) + max(seconds, 0.0)

    @contextmanager
    def measure(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.add(name, time.perf_counter() - start)

    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self._started) * 1000.0

    def snapshot(self) -> dict[str, int]:
        """Millisecond buckets rounded to ints, plus total server time so far."""
        data = {name: int(round(value * 1000.0)) for name, value in self._marks.items()}
        data["server_total"] = int(round(self.elapsed_ms()))
        return data


def pick_usage_counts(usage: object, prompt_total: int, completion_total: int) -> tuple[int, int]:
    """Take the highest prompt/completion counts seen while streaming.

    Streaming reports cumulative usage per chunk, so keeping the maximum gives the
    real prompt size and the final completion size without extra API calls.
    """
    if usage is None:
        return prompt_total, completion_total
    prompt = int(getattr(usage, "prompt_token_count", 0) or 0)
    completion = int(getattr(usage, "candidates_token_count", 0) or 0)
    return max(prompt_total, prompt), max(completion_total, completion)


# Names used across the stack (kept stable for the frontend and for tests).
T_REQUESTS_DB = "db_query"
T_LLM_CLIENT = "gemini_client_get"
T_LLM_TTFT = "gemini_ttft"
T_LLM_STREAM = "gemini_stream"
T_GROQ_TTFT = "groq_ttft"
T_GROQ_STREAM = "groq_stream"
T_MCP_CONNECT = "mcp_connect"
T_MCP_INIT = "mcp_initialize"
T_MCP_DISCOVERY = "mcp_tool_discovery"
T_MCP_TOOLS = "mcp_tool_calls"
T_PROMPT_BUILD = "prompt_build"
