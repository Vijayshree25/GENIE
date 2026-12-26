"""Groq (OpenAI-compatible) fallback provider for the Twiggy Genie agent.

Gemini stays the primary provider. This module only translates the agent's
existing tool declarations and conversation state into the OpenAI-compatible
chat-completions wire format and streams normalized events back. It contains no
ordering, allergen, budget or confirmation logic: every tool call still goes
through the same authenticated MCP endpoint and server-side guardrails.
"""
from __future__ import annotations

import json
import ssl
from typing import Any, AsyncIterator

import httpx
from google.genai import types

from .config import settings

_SSL_CONTEXT: ssl.SSLContext | None = None


class GroqError(Exception):
    """A Groq request failed (HTTP error, malformed stream, transport error)."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _ssl_context() -> ssl.SSLContext:
    global _SSL_CONTEXT
    if _SSL_CONTEXT is None:
        _SSL_CONTEXT = ssl.create_default_context()
    return _SSL_CONTEXT


def groq_http_client() -> httpx.AsyncClient:
    """Factory kept separate so tests can substitute an ``httpx.MockTransport``."""
    timeout = max(1.0, float(settings.groq_timeout_ms or 45000) / 1000.0)
    return httpx.AsyncClient(timeout=httpx.Timeout(timeout), verify=_ssl_context())


# --------------------------------------------------------------------------- schema conversion
def _type_name(value: Any) -> str:
    raw = getattr(value, "value", value)
    if raw is None:
        return "string"
    name = str(raw).split(".")[-1].upper()
    return {
        "OBJECT": "object",
        "STRING": "string",
        "INTEGER": "integer",
        "NUMBER": "number",
        "BOOLEAN": "boolean",
        "ARRAY": "array",
    }.get(name, "string")


def schema_to_json(schema: Any) -> dict[str, Any]:
    """Convert a ``google.genai.types.Schema`` into a JSON Schema dict."""
    if schema is None:
        return {"type": "object", "properties": {}}
    if isinstance(schema, dict):
        return schema

    result: dict[str, Any] = {"type": _type_name(getattr(schema, "type", None))}
    description = getattr(schema, "description", None)
    if description:
        result["description"] = description
    enum = getattr(schema, "enum", None)
    if enum:
        result["enum"] = list(enum)
    properties = getattr(schema, "properties", None)
    if properties:
        result["properties"] = {
            key: schema_to_json(value) for key, value in properties.items()
        }
    required = getattr(schema, "required", None)
    if required:
        result["required"] = list(required)
    items = getattr(schema, "items", None)
    if items is not None:
        result["items"] = schema_to_json(items)
    return result


def to_openai_tools(declarations: list[types.FunctionDeclaration] | None) -> list[dict[str, Any]]:
    """Translate Gemini function declarations into OpenAI ``tools`` entries."""
    tools: list[dict[str, Any]] = []
    for declaration in declarations or []:
        parameters = schema_to_json(getattr(declaration, "parameters", None))
        if parameters.get("type") != "object":
            parameters = {"type": "object", "properties": {}}
        parameters.setdefault("properties", {})
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": declaration.name,
                    "description": getattr(declaration, "description", "") or "",
                    "parameters": parameters,
                },
            }
        )
    return tools


# --------------------------------------------------------------------------- history conversion
def contents_to_messages(
    system_instruction: str,
    contents: list[types.Content],
) -> list[dict[str, Any]]:
    """Render the Gemini conversation state as OpenAI chat messages.

    Tool calls/results produced by earlier Gemini steps become plain-text
    assistant/user turns (they have no OpenAI tool-call IDs), which preserves
    multi-turn context without changing any tool behaviour.
    """
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_instruction}
    ]
    for content in contents:
        role = "assistant" if getattr(content, "role", "user") == "model" else "user"
        texts: list[str] = []
        calls: list[str] = []
        results: list[dict[str, Any]] = []
        for part in getattr(content, "parts", None) or []:
            function_call = getattr(part, "function_call", None)
            function_response = getattr(part, "function_response", None)
            if function_call:
                args = json.dumps(dict(function_call.args or {}), default=str)
                calls.append(f"{function_call.name}({args})")
            elif function_response:
                results.append(
                    {
                        "name": function_response.name,
                        "result": function_response.response,
                    }
                )
            else:
                text = getattr(part, "text", None)
                if text:
                    texts.append(text)

        if calls:
            prefix = "".join(texts)
            body = "[tool calls] " + "; ".join(calls)
            messages.append(
                {
                    "role": "assistant",
                    "content": f"{prefix}\n{body}" if prefix else body,
                }
            )
        elif results:
            messages.append(
                {
                    "role": "user",
                    "content": "[tool results] " + json.dumps(results, default=str),
                }
            )
        elif texts:
            messages.append({"role": role, "content": "".join(texts)})
    return messages


# --------------------------------------------------------------------------- streaming
def _usage_int(usage: dict[str, Any], key: str) -> int:
    try:
        return int(usage.get(key) or 0)
    except (TypeError, ValueError):
        return 0


def _error_detail(body: bytes) -> str:
    try:
        payload = json.loads(body.decode("utf-8", errors="replace"))
        error = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
        if isinstance(error, str):
            return error
    except (ValueError, AttributeError):
        pass
    return body.decode("utf-8", errors="replace")[:300] or "Groq request failed"


async def stream_groq_chat(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Yield normalized Groq stream events.

    Event shapes:
      ``{"type": "text", "text": str}``
      ``{"type": "tool_call_delta", "index": int, "id": str|None, "name": str, "arguments": str}``
      ``{"type": "usage", "prompt_tokens": int, "completion_tokens": int}``
    """
    if not settings.groq_api_key:
        raise GroqError("GROQ_API_KEY is not configured")

    base_url = (settings.groq_base_url or "https://api.groq.com/openai/v1").rstrip("/")
    url = base_url + "/chat/completions"
    payload: dict[str, Any] = {
        "model": settings.groq_model,
        "messages": messages,
        "stream": True,
        "temperature": 0.3,
        "stream_options": {"include_usage": True},
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }

    try:
        async with groq_http_client() as client:
            async with client.stream("POST", url, headers=headers, json=payload) as response:
                if response.status_code >= 400:
                    body = await response.aread()
                    raise GroqError(
                        f"Groq returned HTTP {response.status_code}: {_error_detail(body)}",
                        status_code=response.status_code,
                    )
                async for raw_line in response.aiter_lines():
                    line = raw_line.strip()
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        if data == "[DONE]":
                            break
                        continue
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue

                    usage = chunk.get("usage")
                    if isinstance(usage, dict):
                        prompt_tok = _usage_int(usage, "prompt_tokens")
                        completion_tok = _usage_int(usage, "completion_tokens")
                        yield {
                            "type": "usage",
                            "prompt_tokens": prompt_tok,
                            "completion_tokens": completion_tok,
                        }

                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yield {"type": "text", "text": content}
                        for tool_call in delta.get("tool_calls") or []:
                            function = tool_call.get("function") or {}
                            yield {
                                "type": "tool_call_delta",
                                "index": int(tool_call.get("index") or 0),
                                "id": tool_call.get("id"),
                                "name": function.get("name") or "",
                                "arguments": function.get("arguments") or "",
                            }
    except GroqError:
        raise
    except httpx.TimeoutException as exc:
        raise GroqError(f"Groq timed out: {exc}") from exc
    except httpx.HTTPError as exc:
        raise GroqError(f"Groq request failed: {exc}") from exc
