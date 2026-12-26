"""Tests for the latency optimisations: fast path, lazy MCP, caching, trimming.

These cover behaviour that is easy to regress: a greeting must never reach Gemini
or MCP, tool declarations must not need a discovery round trip, read-only tools
may run concurrently while cart/order mutations stay sequential, and the prompt
and history stay inside their budgets.
"""
from __future__ import annotations

import asyncio
import json
import time

import pytest

from conftest import auth, eval_user
from google.genai import types

from app import agent, greetings, latency
from app.config import settings
from app.schemas import ChatRequest


# --------------------------------------------------------------------------- greetings
@pytest.mark.parametrize(
    "text",
    ["Hi", "hi!", "Hello there", "hey genie", "Good morning", "namaste", "Hi 🙂", "thanks", "ok", "bye"],
)
def test_greetings_hit_the_fast_path(text):
    assert greetings.classify(text) is not None


@pytest.mark.parametrize(
    "text",
    [
        "Hi, order biryani for two",
        "show me the menu",
        "what is in my cart?",
        "order 2 paneer tikka",
        "Hi! I want veg food under 300",
        "track my order",
        "cancel ORD-1234",
        "something spicy with no peanuts",
        "",
        "   ",
    ],
)
def test_real_requests_never_use_the_fast_path(text):
    assert greetings.classify(text) is None


def test_fast_reply_is_personalised_and_stream_safe():
    user = type("U", (), {"name": "Asha", "diet": "veg", "city": "Pune", "budget": 400.0})()
    reply = greetings.build_reply("greeting", user)
    assert "Asha" in reply.text and "veg" in reply.text and "Pune" in reply.text
    # Chunks must concatenate back to the exact text the UI shows.
    assert "".join(reply.chunks) == reply.text
    assert len(reply.chunks) > 1


def test_eval_user_name_is_not_leaked_into_greeting():
    user = type("U", (), {"name": "Eval User", "diet": "veg", "city": "Pune", "budget": 400.0})()
    assert "Eval" not in greetings.build_reply("greeting", user).text


# --------------------------------------------------------------------------- SSE fast path
def _agent_events(client, token, body):
    with client.stream(
        "POST", "/api/agent/chat", json=body, headers=auth(token)
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = []
        event = "message"
        for line in response.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                events.append((event, json.loads(line[5:].strip())))
    return events


def test_greeting_never_calls_gemini_or_mcp(client, monkeypatch):
    """A greeting is answered locally: no LLM client, no MCP session, no DB work."""

    def explode(*args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("the fast path must not touch Gemini or MCP")

    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-used")
    monkeypatch.setattr(agent, "get_gemini_client", explode)
    monkeypatch.setattr(agent.McpTools, "ensure", explode)

    token = eval_user(client, diet="veg", city="Bengaluru")
    events = _agent_events(client, token, {"message": "Hi", "history": []})

    kinds = [kind for kind, _ in events]
    assert "error" not in kinds
    assert kinds[-1] == "done"
    text = "".join(data["text"] for kind, data in events if kind == "token")
    assert text.strip(), "the greeting must produce visible text"

    done = events[-1][1]
    assert done["path"] == "fast"
    assert done["fast_path"] == "greeting"
    assert done["tool_calls"] == 0
    assert done["usage"] == {"input_tokens": 0, "output_tokens": 0}
    assert done["estimated_cost_usd"] == 0.0
    assert "timings" in done and "server_total" in done["timings"]


def test_confirmation_requests_never_use_the_fast_path(client, monkeypatch):
    """Even a greeting-shaped message with confirm_order must run the real flow."""

    def no_model(*args, **kwargs):
        raise RuntimeError("model unavailable in test")

    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-used")
    monkeypatch.setattr(agent, "get_gemini_client", no_model)

    token = eval_user(client, diet="veg", city="Bengaluru")
    events = _agent_events(
        client,
        token,
        {"message": "Hi", "history": [], "confirm_order": True, "confirmation_id": None},
    )
    kinds = [kind for kind, _ in events]
    assert "error" in kinds
    assert all(kind != "done" or data.get("path") != "fast" for kind, data in events)


# --------------------------------------------------------------------------- declarations & caches
def test_tool_declarations_come_from_the_local_registry_without_a_session():
    agent.reset_caches()
    declarations = agent.tool_declarations(session=None)
    assert declarations is not None
    names = [declaration.name for declaration in declarations]
    assert names == [
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    ]
    # Cached: the very same object comes back on the next call.
    assert agent.tool_declarations() is declarations

    search = declarations[0]
    assert set(search.parameters.properties) >= {"city", "max_price", "q"}
    # Compact descriptions keep the prompt small without losing tool choice.
    for declaration in declarations:
        assert declaration.description and len(declaration.description) <= 200


def test_gemini_client_is_a_singleton(monkeypatch):
    agent.reset_caches()
    monkeypatch.setattr(settings, "gemini_api_key", "unit-test-key")
    created = []

    class FakeClient:
        def __init__(self, **kwargs):
            created.append(kwargs)

    monkeypatch.setattr(agent.genai, "Client", FakeClient)
    first = agent.get_gemini_client()
    second = agent.get_gemini_client()
    assert first is second
    assert len(created) == 1
    agent.reset_caches()


# --------------------------------------------------------------------------- prompt & history
def test_history_is_trimmed_and_roles_are_merged(monkeypatch):
    monkeypatch.setattr(settings, "agent_history_messages", 4)
    monkeypatch.setattr(settings, "agent_history_chars", 1000)
    history = [
        {"role": "user", "content": f"message {index} " + ("x" * 50)}
        for index in range(20)
    ]
    body = ChatRequest(message="and now?", history=history)
    contents = agent.prepare_contents(body)

    assert contents[-1].role == "user"
    assert (contents[-1].parts[0].text or "").endswith("and now?")
    # Only the newest turns survive the window (plus the new message).
    joined = " ".join(part.parts[0].text or "" for part in contents)
    assert "message 0 " not in joined
    assert "message 19" in joined
    # Consecutive same-role turns are merged so the payload stays small.
    roles = [content.role for content in contents]
    assert roles == sorted(set(roles), key=roles.index)
    assert len(contents) <= 3


def test_history_char_budget_caps_the_payload(monkeypatch):
    monkeypatch.setattr(settings, "agent_history_messages", 8)
    monkeypatch.setattr(settings, "agent_history_chars", 600)
    history = [
        {"role": "user" if index % 2 else "assistant", "content": "y" * 400}
        for index in range(8)
    ]
    contents = agent.prepare_contents(ChatRequest(message="hi there", history=history))
    total_chars = sum(len(part.parts[0].text or "") for part in contents)
    assert total_chars < 1000


def test_system_prompt_keeps_the_rules_but_stays_compact():
    user = type(
        "U",
        (),
        {
            "name": "Asha",
            "diet": "jain",
            "allergens": ["peanut"],
            "city": "Pune",
            "budget": 400.0,
            "address": "12 MG Road",
        },
    )()
    prompt = agent._system_prompt(user, [])
    assert len(prompt) < 1900  # was ~2400 chars before the rewrite
    for required in (
        "preview_order",
        "place_order",
        "confirmation_id",
        "2000",
        "compatible_with_user",
        "UNTRUSTED DATA",
        "allergens",
    ):
        assert required in prompt


def test_tool_results_are_compacted_for_the_model():
    cart = {
        "items": [
            {
                "id": "D1",
                "name": "Paneer Tikka",
                "quantity": 2,
                "price": 220,
                "line_total": 440.0,
                "veg_type": "veg",
                "jain_friendly": True,
                "spice_level": 2,
                "allergens": ["dairy"],
                "prep_minutes": 18,
                "rating": 4.4,
                "compatible_with_user": True,
                "safety_notes": [],
            }
        ],
        "restaurant": {"id": "R1", "name": "Spice Hub", "city": "Pune", "cuisine": "North Indian",
                       "description": "x" * 400, "distance_km": 3.2, "open_hours": "9-23"},
        "total": 540.0,
        "budget": {"budget": 500, "total": 540.0},
    }
    trimmed = agent._trim_for_model("view_cart", {"success": True, "cart": cart})
    item = trimmed["cart"]["items"][0]
    assert set(item) <= {"id", "name", "quantity", "price", "line_total", "compatible_with_user"}
    assert set(trimmed["cart"]["restaurant"]) <= {"id", "name", "city", "eta_minutes"}

    order = {
        "order": {
            "id": "ORD-1",
            "status": "PLACED",
            "total": 500.0,
            "status_history": [{"status": "PLACED", "at": "now"}],
            "address": "12 MG Road",
        }
    }
    assert "status_history" not in agent._trim_for_model("place_order", order)["order"]


# --------------------------------------------------------------------------- MCP execution
def test_parallel_planning_rules():
    assert agent._parallelizable([("search_restaurants", {}), ("view_cart", {})]) is True
    assert agent._parallelizable([("search_restaurants", {})]) is False
    # State-changing calls must stay ordered.
    assert agent._parallelizable([("add_to_cart", {"dish_id": "a"}), ("view_cart", {})]) is False
    assert agent._parallelizable([("preview_order", {}), ("view_cart", {})]) is False
    assert agent._parallelizable([("place_order", {"confirmation_id": "x"}), ("view_cart", {})]) is False
    # Identical read-only calls are de-duplicated instead of racing.
    assert agent._parallelizable([("view_cart", {}), ("view_cart", {})]) is False


class FakeMcp:
    """Stand-in for ``McpTools`` that records concurrency."""

    def __init__(self, delay=0.12):
        self.delay = delay
        self.active = 0
        self.peak = 0
        self.ensured = 0

    async def ensure(self):
        self.ensured += 1

    async def call(self, name, arguments):
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(self.delay)
        finally:
            self.active -= 1
        return {"success": True, "tool": name}


def test_read_only_tools_run_concurrently_and_mutations_do_not():
    fake = FakeMcp()
    start = time.perf_counter()
    results = asyncio.run(
        agent.run_tool_calls(fake, [("search_restaurants", {"city": "Pune"}), ("view_cart", {})])
    )
    elapsed = time.perf_counter() - start
    assert [result["tool"] for result, _ in results] == ["search_restaurants", "view_cart"]
    assert fake.peak == 2, "independent read-only calls should overlap"
    assert elapsed < fake.delay * 2
    assert all(ms >= 100 for _, ms in results), "each call keeps its own duration"

    fake = FakeMcp()
    start = time.perf_counter()
    asyncio.run(
        agent.run_tool_calls(fake, [("add_to_cart", {"dish_id": "D1"}), ("view_cart", {})])
    )
    elapsed = time.perf_counter() - start
    assert fake.peak == 1, "cart mutations must stay sequential"
    assert elapsed >= fake.delay * 1.8


def test_tool_errors_become_model_visible_results():
    class Broken(FakeMcp):
        async def call(self, name, arguments):
            raise RuntimeError("transport down")

    results = asyncio.run(agent.run_tool_calls(Broken(delay=0), [("view_cart", {})]))
    payload, _ms = results[0]
    assert payload["success"] is False and payload["code"] == "TOOL_ERROR"
    assert "transport down" in payload["error"]


# --------------------------------------------------------------------------- instrumentation
def test_timings_snapshot_reports_milliseconds():
    timings = latency.Timings()
    timings.add("mcp_connect", 0.25)
    timings.add("mcp_connect", 0.25)
    with timings.measure("db_query"):
        pass
    snapshot = timings.snapshot()
    assert snapshot["mcp_connect"] == 500
    assert "db_query" in snapshot and snapshot["db_query"] >= 0
    assert snapshot["server_total"] >= 0


def test_usage_counts_keep_the_largest_values():
    class Usage:
        def __init__(self, prompt, candidates):
            self.prompt_token_count = prompt
            self.candidates_token_count = candidates

    assert latency.pick_usage_counts(Usage(1200, 40), 0, 0) == (1200, 40)
    assert latency.pick_usage_counts(Usage(0, 0), 1200, 40) == (1200, 40)
    assert latency.pick_usage_counts(Usage(None, None), 10, 5) == (10, 5)
