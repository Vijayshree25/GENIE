"""Repeated identical get_menu calls in one request must hit the cache."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from app import agent
from app.latency import Timings


class FakeSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def call_tool(self, name: str, arguments: dict):
        self.calls.append((name, dict(arguments)))
        restaurant = arguments.get("restaurant_id", "R1")
        return SimpleNamespace(
            isError=False,
            structuredContent={
                "success": True,
                "restaurant": {"id": restaurant, "name": f"Test {restaurant}"},
                "dishes": [],
            },
            content=[],
        )


class FakeMcpTools(agent.McpTools):
    def __init__(self) -> None:
        super().__init__("http://unused", "token", Timings())
        self.session = FakeSession()

    async def ensure(self):
        return self.session


def test_repeated_get_menu_calls_are_served_from_cache():
    tools = FakeMcpTools()
    first = asyncio.run(tools.call("get_menu", {"restaurant_id": "R1"}))
    second = asyncio.run(tools.call("get_menu", {"restaurant_id": "R1"}))

    assert first == second
    assert first["restaurant"]["id"] == "R1"
    assert len(tools.session.calls) == 1

    # A different restaurant is a different menu and must still be fetched.
    other = asyncio.run(tools.call("get_menu", {"restaurant_id": "R2"}))
    assert other["restaurant"]["id"] == "R2"
    assert len(tools.session.calls) == 2
