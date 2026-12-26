"""Regression tests for Gemini function-call continuation and thought signatures.

The installed google-genai SDK strips unknown fields, so a version without
``Part.thought_signature`` breaks multi-step function calling on Gemini 3.x
models: the replayed function-call turn loses its signature and the API rejects
it with a 400. These tests assert the agent:

* keeps the original streamed Part (including thought_signature) when it
  replays the model turn in the next step;
* makes exactly two model calls for a one-tool turn (no retry / duplicate call);
* retains the text-only history recovery as a safety fallback if an older
  provider/SDK still rejects a replay, without invoking the Groq fallback.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from conftest import auth, eval_user
from google.genai import types

from app import agent, groq_provider
from app.config import settings


# --------------------------------------------------------------------------- helpers
class GeminiFailure(Exception):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _chunk(parts: list[types.Part]):
    return SimpleNamespace(
        usage_metadata=None,
        candidates=[
            SimpleNamespace(content=types.Content(role="model", parts=parts))
        ],
    )


def _snapshot(contents: list[types.Content]) -> list[dict]:
    """Copy the request contents at call time (the agent mutates the list later)."""
    out: list[dict] = []
    for content in contents:
        parts: list[dict] = []
        for part in content.parts or []:
            function_call = getattr(part, "function_call", None)
            function_response = getattr(part, "function_response", None)
            parts.append(
                {
                    "text": getattr(part, "text", None),
                    "function_call": function_call.name if function_call else None,
                    "function_response": (
                        function_response.name if function_response else None
                    ),
                    "thought_signature": getattr(part, "thought_signature", None),
                }
            )
        out.append({"role": content.role, "parts": parts})
    return out


class ScriptedGeminiClient:
    """Returns scripted streams or raises scripted errors, one per model call."""

    def __init__(self, script: list) -> None:
        self.script = script
        self.calls: list[list[dict]] = []

    @property
    def aio(self):
        return self

    @property
    def models(self):
        return self

    async def generate_content_stream(self, *, model, contents, config):
        self.calls.append(_snapshot(contents))
        item = self.script[len(self.calls) - 1]
        if isinstance(item, BaseException):
            raise item

        async def _gen():
            for chunk in item:
                yield chunk

        return _gen()


def _events(client, token, body):
    with client.stream(
        "POST", "/api/agent/chat", json=body, headers=auth(token)
    ) as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].startswith("text/event-stream")
        events = []
        event = "message"
        for line in response.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                events.append((event, json.loads(line[5:].strip())))
    return events


def _fake_tool_execution(monkeypatch):
    calls: list[tuple[str, dict]] = []

    async def fake_run_tool_calls(mcp_tools, requested):
        calls.extend(requested)
        return [
            (
                {
                    "success": True,
                    "restaurants": [
                        {
                            "id": "R1",
                            "name": "Spice Hub",
                            "city": "Pune",
                            "cuisine": "North Indian",
                            "rating": 4.4,
                            "eta_minutes": 30,
                        }
                    ],
                },
                5.0,
            )
            for _ in requested
        ]

    monkeypatch.setattr(agent, "run_tool_calls", fake_run_tool_calls)
    return calls


# --------------------------------------------------------------------------- SDK contract
def test_sdk_roundtrips_thought_signature():
    """The pinned google-genai version must keep thought_signature on Part."""
    part = types.Part(
        function_call=types.FunctionCall(
            name="search_restaurants", args={"city": "Pune"}
        ),
        thought_signature=b"opaque-sig-123",
    )
    dumped = part.model_dump(exclude_none=True)
    assert dumped["thought_signature"] == b"opaque-sig-123"
    rebuilt = types.Part.model_validate(dumped)
    assert rebuilt.thought_signature == b"opaque-sig-123"


# --------------------------------------------------------------------------- continuation
def test_function_call_continuation_preserves_thought_signature(client, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    signature = b"opaque-sig-123"
    tool_part = types.Part(
        function_call=types.FunctionCall(
            name="search_restaurants", args={"city": "Pune"}
        ),
        thought_signature=signature,
    )
    gemini = ScriptedGeminiClient(
        [
            [_chunk([tool_part])],
            [_chunk([types.Part.from_text(text="Here are some places.")])],
        ]
    )
    monkeypatch.setattr(agent, "get_gemini_client", lambda: gemini)
    tool_calls = _fake_tool_execution(monkeypatch)

    token = eval_user(client, diet="veg", city="Pune")
    events = _events(
        client, token, {"message": "Find a veg restaurant in Pune", "history": []}
    )

    kinds = [kind for kind, _ in events]
    assert "error" not in kinds
    assert "notice" not in kinds, "a valid signature must not trigger the text-only fallback"
    assert kinds[-1] == "done"
    assert events[-1][1]["provider"] == "gemini"
    assert events[-1][1]["tool_calls"] == 1
    assert tool_calls == [("search_restaurants", {"city": "Pune"})]

    text = "".join(
        data["text"] for kind, data in events if kind == "token" and data.get("text")
    )
    assert "Here are some places." in text

    # Exactly two model calls: the tool-call step and the one continuation step.
    assert len(gemini.calls) == 2

    # The second call replays the original function call WITH its signature
    # (not stripped or flattened to text).
    replay = gemini.calls[1]
    model_parts = [
        part
        for message in replay
        if message["role"] == "model"
        for part in message["parts"]
    ]
    function_call_parts = [part for part in model_parts if part["function_call"]]
    assert function_call_parts
    assert function_call_parts[0]["function_call"] == "search_restaurants"
    assert function_call_parts[0]["thought_signature"] == signature

    # The function response is still sent as a native function_response part.
    user_parts = [
        part
        for message in replay
        if message["role"] == "user"
        for part in message["parts"]
    ]
    assert any(part["function_response"] == "search_restaurants" for part in user_parts)


def test_no_duplicate_model_call_after_tool_results(client, monkeypatch):
    """One tool turn must not trigger a retry or an extra model call."""
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    gemini = ScriptedGeminiClient(
        [
            [
                _chunk(
                    [
                        types.Part(
                            function_call=types.FunctionCall(
                                name="view_cart", args={}
                            ),
                            thought_signature=b"cart-sig",
                        )
                    ]
                )
            ],
            [_chunk([types.Part.from_text(text="Your cart is empty.")])],
        ]
    )
    monkeypatch.setattr(agent, "get_gemini_client", lambda: gemini)
    _fake_tool_execution(monkeypatch)

    token = eval_user(client, diet="veg", city="Pune")
    events = _events(client, token, {"message": "What is in my cart?", "history": []})

    assert "error" not in [kind for kind, _ in events]
    assert events[-1][0] == "done"
    assert len(gemini.calls) == 2


# --------------------------------------------------------------------------- safety fallback
def test_signature_rejection_recovers_via_text_history_without_groq(client, monkeypatch):
    """If an older provider still rejects the replay, the text fallback still works."""
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(settings, "groq_api_key", "test-groq-key")

    def groq_must_not_run():  # pragma: no cover - must never execute
        raise AssertionError("Groq must not be called for a Gemini signature error")

    monkeypatch.setattr(groq_provider, "groq_http_client", groq_must_not_run)

    gemini = ScriptedGeminiClient(
        [
            [
                _chunk(
                    [
                        types.Part(
                            function_call=types.FunctionCall(
                                name="search_restaurants", args={"city": "Pune"}
                            )
                        )
                    ]
                )
            ],
            GeminiFailure(
                "400 INVALID_ARGUMENT: Function call is missing a thought_signature "
                "in functionCall parts.",
                400,
            ),
            [_chunk([types.Part.from_text(text="Recovered answer.")])],
        ]
    )
    monkeypatch.setattr(agent, "get_gemini_client", lambda: gemini)
    _fake_tool_execution(monkeypatch)

    token = eval_user(client, diet="veg", city="Pune")
    events = _events(client, token, {"message": "Find a veg restaurant in Pune", "history": []})

    assert "error" not in [kind for kind, _ in events]
    assert not [kind for kind, _ in events if kind == "notice"]
    assert events[-1][0] == "done"
    assert events[-1][1]["provider"] == "gemini"
    assert len(gemini.calls) == 3  # step 1 + rejected step 2 + text-history retry

    text = "".join(
        data["text"] for kind, data in events if kind == "token" and data.get("text")
    )
    assert "Recovered answer." in text

    # The retry flattened function call/results into plain text.
    retry_texts = " ".join(
        part["text"] or ""
        for message in gemini.calls[2]
        for part in message["parts"]
    )
    assert "[tool calls]" in retry_texts
    assert "[tool results]" in retry_texts
    assert not any(
        part["function_call"]
        for message in gemini.calls[2]
        for part in message["parts"]
    )


def test_successful_search_then_continuation_failure_returns_graceful_response(client, monkeypatch):
    """A completed tool result must survive a failed follow-up model call."""
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(settings, "groq_api_key", None)
    tool_part = types.Part(
        function_call=types.FunctionCall(
            name="search_restaurants", args={"city": "Bengaluru", "veg": True}
        ),
        thought_signature=b"search-sig",
    )
    gemini = ScriptedGeminiClient(
        [
            [_chunk([tool_part])],
            GeminiFailure("503 UNAVAILABLE: model backend overloaded", 503),
        ]
    )
    monkeypatch.setattr(agent, "get_gemini_client", lambda: gemini)
    _fake_tool_execution(monkeypatch)

    res = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    assert res.status_code == 200
    token = res.json()["token"]
    events = _events(
        client,
        token,
        {"message": "Find vegetarian restaurants in Bengaluru.", "history": []},
    )

    kinds = [kind for kind, _ in events]
    assert "error" not in kinds, "a successful search must not end in an error state"
    assert "ui" in kinds
    restaurants_events = [data for kind, data in events if kind == "ui"]
    assert any(e["kind"] == "restaurants" and e["data"] for e in restaurants_events)

    text = "".join(
        data["text"] for kind, data in events if kind == "token" and data.get("text")
    )
    assert "matching restaurants" in text

    assert kinds[-1] == "done"
    done = events[-1][1]
    assert done["provider"] == "gemini"
    assert done["degraded"] is True
    assert done["tool_calls"] == 1

