"""Regression tests for the multi-turn "Shah Hotel" conversation.

Turn 1: user asks for chicken biryani for two.
Turn 2: user replies with a city and a restaurant name that does not exist in
the dataset. The agent must keep turn-1 history, search the exact city/name
(after model interpretation), return an empty restaurant list, and finish with
a useful clarification instead of an error.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from google.genai import types

from conftest import auth, mcp_call, user_for_token
from app import agent
from app.config import settings
from app.schemas import ChatRequest


# --------------------------------------------------------------------------- helpers
class ScriptedGemini:
    def __init__(self, script: list) -> None:
        self.script = script
        self.calls: list[list[types.Content]] = []

    @property
    def aio(self):
        return self

    @property
    def models(self):
        return self

    async def generate_content_stream(self, *, model, contents, config):
        # Snapshot the exact contents passed to the model for this call.
        self.calls.append(
            [
                types.Content(
                    role=content.role,
                    parts=[
                        types.Part(
                            text=getattr(part, "text", None),
                            thought_signature=getattr(part, "thought_signature", None),
                            function_call=getattr(part, "function_call", None),
                        )
                        for part in (content.parts or [])
                    ],
                )
                for content in contents
            ]
        )
        item = self.script[len(self.calls) - 1]
        if isinstance(item, BaseException):
            raise item

        async def _gen():
            for chunk in item:
                yield chunk

        return _gen()


def _chunk(parts: list[types.Part]):
    return SimpleNamespace(
        usage_metadata=None,
        candidates=[
            SimpleNamespace(content=types.Content(role="model", parts=parts))
        ],
    )


def _events(client, token, body):
    with client.stream(
        "POST", "/api/agent/chat", json=body, headers=auth(token)
    ) as response:
        assert response.status_code == 200, response.read()
        events = []
        event = "message"
        for line in response.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                events.append((event, json.loads(line[5:].strip())))
    return events


def _token(client) -> str:
    res = client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    assert res.status_code == 200
    return res.json()["token"]


# --------------------------------------------------------------------------- tests
def test_prepare_contents_preserves_previous_turn():
    body = ChatRequest(
        message="Bangalore from Shah Hotel.",
        history=[
            {"role": "user", "content": "Chicken biryani for two."},
            {
                "role": "assistant",
                "content": "Sure! Which area or restaurant would you like to order from?",
            },
        ],
    )
    contents = agent.prepare_contents(body)
    assert [c.role for c in contents] == ["user", "model", "user"]
    assert "Chicken biryani for two." in (contents[0].parts[0].text or "")
    assert "Which area or restaurant" in (contents[1].parts[0].text or "")
    assert "Bangalore from Shah Hotel." in (contents[2].parts[0].text or "")


def test_shah_hotel_is_not_in_dataset(client):
    token = _token(client)
    user = user_for_token(token)
    res = mcp_call(
        user.id,
        "search_restaurants",
        city="Bengaluru",
        q="Shah Hotel",
    )
    assert res["success"] is True
    assert res["restaurants"] == []


def test_turn_two_keeps_history_searches_once_and_clarifies(client, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(settings, "groq_api_key", None)
    monkeypatch.setattr(settings, "agent_fast_path_enabled", True)

    turn1_user = "Chicken biryani for two."
    turn1_assistant = "Sure! Which area or restaurant would you like to order from?"
    turn2_user = "Bangalore from Shah Hotel."

    gemini = ScriptedGemini(
        [
            [
                _chunk(
                    [
                        types.Part(
                            function_call=types.FunctionCall(
                                name="search_restaurants",
                                args={"city": "Bengaluru", "q": "Shah Hotel"},
                            ),
                            thought_signature=b"search-sig",
                        )
                    ]
                )
            ],
            [
                _chunk(
                    [
                        types.Part.from_text(
                            text="I couldn't find 'Shah Hotel' in Bengaluru. Could you check the name or share another restaurant?"
                        )
                    ]
                )
            ],
        ]
    )
    monkeypatch.setattr(agent, "get_gemini_client", lambda: gemini)

    tool_calls: list[tuple[str, dict]] = []

    async def fake_run_tool_calls(mcp_tools, calls):
        tool_calls.extend(calls)
        return [
            ({"success": True, "restaurants": []}, 5.0)
            for _ in calls
        ]

    monkeypatch.setattr(agent, "run_tool_calls", fake_run_tool_calls)

    token = _token(client)
    events = _events(
        client,
        token,
        {
            "message": turn2_user,
            "history": [
                {"role": "user", "content": turn1_user},
                {"role": "assistant", "content": turn1_assistant},
            ],
        },
    )

    kinds = [kind for kind, _ in events]
    assert "error" not in kinds
    assert kinds[-1] == "done"

    # Turn-1 history was sent to the model in the turn-2 request.
    model_input = gemini.calls[0]
    all_text = " ".join(
        part.text or ""
        for content in model_input
        for part in (content.parts or [])
    )
    assert turn1_user in all_text
    assert "Which area or restaurant" in all_text
    assert turn2_user in all_text

    # The lookup used the correct city + restaurant query and ran once.
    assert tool_calls == [("search_restaurants", {"city": "Bengaluru", "q": "Shah Hotel"})]
    assert len(gemini.calls) == 2

    ui_events = [data for kind, data in events if kind == "ui"]
    assert any(
        ui["kind"] == "restaurants" and ui["data"] == []
        for ui in ui_events
    )

    text = "".join(
        data["text"] for kind, data in events if kind == "token" and data.get("text")
    )
    assert "Shah Hotel" in text and "couldn't find" in text.lower()

    done = events[-1][1]
    assert done["tool_calls"] == 1
    assert done["provider"] == "gemini"
