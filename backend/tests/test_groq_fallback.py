"""Groq fallback tests: activation, tool calls, streaming and failures.

The real Gemini/Groq network calls are replaced with deterministic fakes:
an async generator that raises Google-style 429/5xx errors, and an
``httpx.MockTransport`` that streams OpenAI-compatible SSE chunks. The agent's
MCP execution is stubbed only where a test needs canned tool results; tool
contract and guardrail tests live in the existing suites.
"""
from __future__ import annotations

import json

import httpx
import pytest

from conftest import auth, eval_user
from app import agent, groq_provider
from app.config import settings


# --------------------------------------------------------------------------- helpers
class GeminiFailure(Exception):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class FakeGeminiClient:
    """Mimics the part of ``genai.Client`` the agent uses, failing on stream open."""

    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    @property
    def aio(self):
        return self

    @property
    def models(self):
        return self

    async def generate_content_stream(self, **kwargs):
        raise self.exc


def _install_gemini_failure(monkeypatch, exc: Exception) -> None:
    monkeypatch.setattr(agent, "get_gemini_client", lambda: FakeGeminiClient(exc))


def _sse_body(chunks: list[dict]) -> bytes:
    parts = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    parts.append("data: [DONE]\n\n")
    return "".join(parts).encode()


def _text_response(texts: list[str], prompt: int = 900, completion: int = 25) -> bytes:
    chunks = [
        {"choices": [{"delta": {"content": text}}]} for text in texts
    ]
    chunks.append(
        {
            "choices": [],
            "usage": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
            },
        }
    )
    return _sse_body(chunks)


def _install_groq(monkeypatch, responses: list[httpx.Response]):
    """Install a MockTransport with scripted responses and capture the requests."""
    recorded: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        index = len(recorded) - 1
        if index < len(responses):
            return responses[index]
        return httpx.Response(500, json={"error": {"message": "unexpected extra call"}})

    factory = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(groq_provider, "groq_http_client", factory)
    monkeypatch.setattr(settings, "groq_api_key", "test-groq-key")
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-20b")
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    return recorded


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


# --------------------------------------------------------------------------- fallback activation
def test_gemini_429_falls_back_to_groq_and_streams(client, monkeypatch):
    _install_gemini_failure(
        monkeypatch, GeminiFailure("429 RESOURCE_EXHAUSTED: quota exceeded", 429)
    )
    recorded = _install_groq(
        monkeypatch,
        [httpx.Response(200, content=_text_response(["Try the ", "paneer tikka."]))],
    )

    token = eval_user(client, diet="veg", city="Bengaluru")
    events = _events(
        client,
        token,
        {
            "message": "Suggest dinner under 300",
            "history": [
                {"role": "user", "content": "I like spicy food"},
                {"role": "assistant", "content": "Noted, I will keep it spicy."},
            ],
        },
    )

    kinds = [kind for kind, _ in events]
    assert "error" not in kinds
    assert kinds[-1] == "done"
    assert kinds.count("notice") == 1
    assert "backup" in next(data["message"] for kind, data in events if kind == "notice")

    text = "".join(data["text"] for kind, data in events if kind == "token" and data.get("text"))
    assert text == "Try the paneer tikka."

    done = events[-1][1]
    assert done["path"] == "llm"
    assert done["provider"] == "groq"
    assert done["fallback_from"] == "gemini"
    assert done["tool_calls"] == 0
    assert done["usage"] == {"input_tokens": 900, "output_tokens": 25}
    assert "groq_ttft" in done["timings"]
    assert "groq_stream" in done["timings"]

    # Request shape sent to Groq.
    assert len(recorded) == 1
    request = recorded[0]
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-groq-key"
    payload = json.loads(request.content)
    assert payload["model"] == "openai/gpt-oss-20b"
    assert payload["stream"] is True
    assert payload["temperature"] == 0.3

    # All eight MCP tools are offered with the same names/contracts.
    tool_names = [tool["function"]["name"] for tool in payload["tools"]]
    assert tool_names == [
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    ]
    for tool in payload["tools"]:
        assert tool["type"] == "function"
        assert tool["function"]["parameters"]["type"] == "object"
        assert "properties" in tool["function"]["parameters"]

    # Safety rules and multi-turn history are preserved in the fallback context.
    messages = payload["messages"]
    assert messages[0]["role"] == "system"
    for rule in ("allergens", "2000", "confirmation_id", "place_order"):
        assert rule in messages[0]["content"]
    contents = [m["content"] for m in messages[1:]]
    assert "I like spicy food" in contents
    assert "Noted, I will keep it spicy." in contents
    assert contents[-1].endswith("Suggest dinner under 300")


def test_missing_gemini_key_uses_configured_groq(client, monkeypatch):
    """The API gate allows a request when only the fallback key is configured."""
    monkeypatch.setattr(settings, "gemini_api_key", None)
    _install_groq(
        monkeypatch,
        [httpx.Response(200, content=_text_response(["Hello from ", "Groq."]))],
    )
    monkeypatch.setattr(
        agent,
        "get_gemini_client",
        lambda: (_ for _ in ()).throw(RuntimeError("GEMINI_API_KEY is not configured")),
    )

    token = eval_user(client, diet="veg", city="Bengaluru")
    events = _events(client, token, {"message": "Suggest a light lunch", "history": []})
    kinds = [kind for kind, _ in events]
    assert "error" not in kinds
    assert kinds[-1] == "done"
    assert events[-1][1]["provider"] == "groq"
    text = "".join(data["text"] for kind, data in events if kind == "token" and data.get("text"))
    assert text == "Hello from Groq."


# --------------------------------------------------------------------------- tool calling
def test_groq_fallback_executes_tool_calls_and_streams_final_answer(client, monkeypatch):
    _install_gemini_failure(
        monkeypatch, GeminiFailure("503 UNAVAILABLE: service temporarily unavailable", 503)
    )
    tool_call_chunks = _sse_body(
        [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "function": {
                                        "name": "search_restaurants",
                                        "arguments": '{"city":',
                                    },
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "function": {"arguments": '"Pune"}'}}
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [],
                "usage": {"prompt_tokens": 800, "completion_tokens": 12},
            },
        ]
    )
    recorded = _install_groq(
        monkeypatch,
        [
            httpx.Response(200, content=tool_call_chunks),
            httpx.Response(
                200,
                content=_text_response(["Found 1 place: ", "Spice Hub."], prompt=1100, completion=30),
            ),
        ],
    )

    tool_calls_seen = []

    async def fake_run_tool_calls(mcp_tools, calls):
        tool_calls_seen.extend(calls)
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
                7.0,
            )
            for _ in calls
        ]

    monkeypatch.setattr(agent, "run_tool_calls", fake_run_tool_calls)

    token = eval_user(client, diet="veg", city="Pune")
    events = _events(
        client, token, {"message": "Find a veg restaurant in Pune", "history": []}
    )

    kinds = [kind for kind, _ in events]
    assert "error" not in kinds
    assert kinds[-1] == "done"
    assert tool_calls_seen == [("search_restaurants", {"city": "Pune"})]

    # Tool traces and UI events still use the existing SSE contract.
    trace_starts = [data for kind, data in events if kind == "trace" and data["phase"] == "start"]
    trace_ends = [data for kind, data in events if kind == "trace" and data["phase"] == "end"]
    assert trace_starts[0]["tool"] == "search_restaurants"
    assert trace_starts[0]["args"] == {"city": "Pune"}
    assert trace_ends[0]["tool"] == "search_restaurants" and trace_ends[0]["ok"] is True

    ui_events = [data for kind, data in events if kind == "ui"]
    assert any(ui["kind"] == "restaurants" for ui in ui_events)

    text = "".join(data["text"] for kind, data in events if kind == "token" and data.get("text"))
    assert "Found 1 place: Spice Hub." in text

    done = events[-1][1]
    assert done["provider"] == "groq"
    assert done["tool_calls"] == 1
    assert done["usage"] == {"input_tokens": 1100, "output_tokens": 30}

    # Second Groq call carries the assistant tool call and the tool result.
    assert len(recorded) == 2
    second = json.loads(recorded[1].content)
    messages = second["messages"]
    assistant_calls = [
        m for m in messages
        if m["role"] == "assistant" and m.get("tool_calls")
    ]
    assert assistant_calls
    assert assistant_calls[0]["tool_calls"][0]["function"]["name"] == "search_restaurants"
    assert assistant_calls[0]["tool_calls"][0]["id"] == "call_1"
    tool_messages = [m for m in messages if m["role"] == "tool"]
    assert tool_messages
    assert tool_messages[0]["tool_call_id"] == "call_1"
    assert "Spice Hub" in tool_messages[0]["content"]


# --------------------------------------------------------------------------- failures
def test_fallback_disabled_without_groq_key_returns_gemini_quota_error(client, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(settings, "groq_api_key", None)
    _install_gemini_failure(
        monkeypatch, GeminiFailure("429 RESOURCE_EXHAUSTED: quota exceeded", 429)
    )

    def explode():  # pragma: no cover - must never be used
        raise AssertionError("Groq must not be called without a key")

    monkeypatch.setattr(groq_provider, "groq_http_client", explode)

    token = eval_user(client, diet="veg", city="Bengaluru")
    events = _events(client, token, {"message": "Suggest dinner under 300", "history": []})

    assert not [kind for kind, _ in events if kind == "done"]
    error = next(data for kind, data in events if kind == "error")
    assert "quota" in error["message"].lower()
    assert error["provider"] == "gemini"
    assert error["code"] == "AI_QUOTA_EXHAUSTED"
    assert "timings" in error


def test_ineligible_gemini_error_does_not_fall_back(client, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(settings, "groq_api_key", "test-groq-key")
    _install_gemini_failure(
        monkeypatch, GeminiFailure("400 INVALID_ARGUMENT: bad request", 400)
    )

    def explode():  # pragma: no cover - must never be used
        raise AssertionError("Groq must not be called for a 400 error")

    monkeypatch.setattr(groq_provider, "groq_http_client", explode)

    token = eval_user(client, diet="veg", city="Bengaluru")
    events = _events(client, token, {"message": "Suggest dinner under 300", "history": []})

    assert not [kind for kind, _ in events if kind == "done"]
    assert not [kind for kind, _ in events if kind == "notice"]
    error = next(data for kind, data in events if kind == "error")
    assert error["provider"] == "gemini"
    assert error["code"] == "AI_UNAVAILABLE"


def test_both_providers_failing_returns_meaningful_sse_error(client, monkeypatch):
    _install_gemini_failure(
        monkeypatch, GeminiFailure("429 RESOURCE_EXHAUSTED: quota exceeded", 429)
    )
    _install_groq(
        monkeypatch,
        [
            httpx.Response(
                503, json={"error": {"message": "Groq is overloaded right now"}}
            )
        ],
    )

    token = eval_user(client, diet="veg", city="Bengaluru")
    events = _events(client, token, {"message": "Suggest dinner under 300", "history": []})

    kinds = [kind for kind, _ in events]
    assert "notice" in kinds
    assert "done" not in kinds
    error = next(data for kind, data in events if kind == "error")
    assert "Gemini" in error["message"] and "Groq" in error["message"]
    assert error["code"] == "AI_PROVIDER_UNAVAILABLE"
    assert error["provider"] == "groq"
    assert "timings" in error and "server_total" in error["timings"]


def test_groq_timeout_surfaces_provider_unavailable_error(client, monkeypatch):
    _install_gemini_failure(
        monkeypatch, GeminiFailure("429 RESOURCE_EXHAUSTED: quota exceeded", 429)
    )

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Groq read timed out", request=request)

    factory = lambda: httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler))
    monkeypatch.setattr(groq_provider, "groq_http_client", factory)
    monkeypatch.setattr(settings, "groq_api_key", "test-groq-key")
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")

    token = eval_user(client, diet="veg", city="Bengaluru")
    events = _events(client, token, {"message": "Suggest dinner under 300", "history": []})

    assert not [kind for kind, _ in events if kind == "done"]
    error = next(data for kind, data in events if kind == "error")
    assert error["code"] == "AI_PROVIDER_UNAVAILABLE"
    assert "Groq fallback" in error["message"]


# --------------------------------------------------------------------------- model configuration
def test_default_groq_model_is_a_supported_tool_calling_model():
    from app.config import Settings

    default_model = Settings.model_fields["groq_model"].default
    assert default_model == "openai/gpt-oss-20b"
    # The retired model must never be the default again.
    assert default_model != "llama-3.3-70b-versatile"
    assert (
        Settings.model_fields["groq_base_url"].default
        == "https://api.groq.com/openai/v1"
    )


# --------------------------------------------------------------------------- schema contract
def test_gemini_tool_history_converts_to_groq_messages():
    from google.genai import types

    contents = [
        types.Content(role="user", parts=[types.Part.from_text(text="Find dinner")]),
        types.Content(
            role="model",
            parts=[
                types.Part.from_function_call(
                    name="search_restaurants", args={"city": "Pune"}
                )
            ],
        ),
        types.Content(
            role="user",
            parts=[
                types.Part.from_function_response(
                    name="search_restaurants",
                    response={"result": {"success": True, "restaurants": []}},
                )
            ],
        ),
    ]
    messages = groq_provider.contents_to_messages("system rules", contents)
    assert messages[0] == {"role": "system", "content": "system rules"}
    assert messages[1] == {"role": "user", "content": "Find dinner"}
    assert messages[2]["role"] == "assistant"
    assert "search_restaurants" in messages[2]["content"]
    assert messages[3]["role"] == "user"
    assert "[tool results]" in messages[3]["content"]
    assert '"success": true' in messages[3]["content"].replace("True", "true")


def test_openai_tool_conversion_preserves_the_eight_mcp_tools():
    declarations = agent.tool_declarations()
    tools = groq_provider.to_openai_tools(declarations)
    assert [tool["function"]["name"] for tool in tools] == [
        declaration.name for declaration in declarations
    ]
    search = tools[0]["function"]["parameters"]
    assert search["type"] == "object"
    assert set(search["properties"]) >= {"city", "cuisine", "max_price", "q"}
    view_cart = next(
        tool for tool in tools if tool["function"]["name"] == "view_cart"
    )
    assert view_cart["function"]["parameters"]["type"] == "object"


def test_groq_tool_success_then_continuation_failure_is_graceful(client, monkeypatch):
    """If Groq executes a search but its follow-up call fails, keep the cards."""
    _install_gemini_failure(
        monkeypatch, GeminiFailure("429 RESOURCE_EXHAUSTED: quota exceeded", 429)
    )
    tool_call_chunks = _sse_body(
        [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "function": {
                                        "name": "search_restaurants",
                                        "arguments": '{"city":"Bengaluru","veg":true}',
                                    },
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    )
    _install_groq(
        monkeypatch,
        [
            httpx.Response(200, content=tool_call_chunks),
            httpx.Response(
                503, json={"error": {"message": "Groq is overloaded right now"}}
            ),
        ],
    )

    async def fake_run_tool_calls(mcp_tools, calls):
        return [
            (
                {
                    "success": True,
                    "restaurants": [
                        {
                            "id": "R031",
                            "name": "Sweet Express 31",
                            "city": "Bengaluru",
                            "cuisine": "Desserts",
                            "rating": 4.7,
                            "eta_minutes": 25,
                        }
                    ],
                },
                5.0,
            )
            for _ in calls
        ]

    monkeypatch.setattr(agent, "run_tool_calls", fake_run_tool_calls)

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
    assert "error" not in kinds, "successful search must not end in error state"
    ui = next(data for kind, data in events if kind == "ui")
    assert ui["kind"] == "restaurants"
    assert ui["data"][0]["name"] == "Sweet Express 31"

    text = "".join(
        data["text"] for kind, data in events if kind == "token" and data.get("text")
    )
    assert "matching restaurants" in text

    done = next(data for kind, data in events if kind == "done")
    assert done["provider"] == "groq"
    assert done["degraded"] is True
    assert done["tool_calls"] == 1
