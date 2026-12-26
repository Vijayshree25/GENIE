"""Latency benchmark for the Twiggy Genie chat endpoint.

Usage
-----
    # Backend must be running (default http://127.0.0.1:8000)
    python scripts/latency_bench.py
    python scripts/latency_bench.py --base http://127.0.0.1:8000 --runs 3

For each probe message it prints client-observed timing (first event, first
token, done) and the server-side breakdown the API returns in the ``done`` event
(``db_query``, ``prompt_build``, ``gemini_client_get``, ``gemini_ttft``,
``mcp_connect``, ``mcp_tool_calls``, ``server_total``; all in milliseconds).

The greeting probes exercise the fast path and should complete in a few
milliseconds without calling Gemini or MCP.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time

import httpx

PROBES = [
    ("Hi", "greeting fast path"),
    ("thanks", "acknowledgement fast path"),
    ("what is in my cart?", "single tool call"),
    ("show me veg restaurants in Bengaluru under 300", "search + answer"),
]


def make_token(client: httpx.Client, base: str) -> str:
    headers = {}
    eval_key = os.environ.get("EVAL_INTERNAL_KEY")
    if eval_key:
        headers["X-Eval-Key"] = eval_key
    response = client.post(
        f"{base}/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
        headers=headers,
    )
    response.raise_for_status()
    return response.json()["token"]


def probe(client: httpx.Client, base: str, bearer: str, message: str) -> dict:
    start = time.perf_counter()
    marks: dict[str, float] = {}
    done: dict | None = None
    reply: list[str] = []

    with client.stream(
        "POST",
        f"{base}/api/agent/chat",
        json={"message": message, "history": []},
        headers={"Authorization": f"Bearer {bearer}"},
        timeout=180,
    ) as response:
        response.raise_for_status()
        event = "message"
        for line in response.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                payload = json.loads(line[5:].strip())
                marks.setdefault("first_event", time.perf_counter())
                if event == "token":
                    marks.setdefault("first_token", time.perf_counter())
                    reply.append(str(payload.get("text", "")))
                elif event == "done":
                    marks["done"] = time.perf_counter()
                    done = payload

    end = time.perf_counter()

    def ms(mark: str) -> int | None:
        at = marks.get(mark)
        return None if at is None else round((at - start) * 1000)

    return {
        "message": message,
        "first_event_ms": ms("first_event"),
        "first_token_ms": ms("first_token"),
        "done_ms": ms("done"),
        "total_ms": round((end - start) * 1000),
        "path": (done or {}).get("path"),
        "usage": (done or {}).get("usage"),
        "server": (done or {}).get("timings", {}),
        "reply": " ".join(reply)[:90].replace("\n", " "),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()

    with httpx.Client() as client:
        try:
            bearer = make_token(client, args.base)
        except httpx.HTTPError as exc:
            raise SystemExit(
                f"Cannot reach the backend at {args.base} ({exc}). Start it with: "
                "uvicorn app.main:app --app-dir backend"
            ) from exc

        for message, label in PROBES:
            samples = [probe(client, args.base, bearer, message) for _ in range(args.runs)]
            first_tokens = [s["first_token_ms"] for s in samples if s["first_token_ms"] is not None]
            totals = [s["total_ms"] for s in samples]
            median = statistics.median(first_tokens) if first_tokens else None
            print(f"\n{message!r}  ({label})")
            print(
                f"  first token: median {median} ms"
                f"   total: median {statistics.median(totals)} ms"
                f"   path: {samples[-1]['path']}"
            )
            last = samples[-1]
            print(f"  server: {json.dumps(last['server'])}")
            print(f"  tokens: {last['usage']}")
            print(f"  reply:  {last['reply']}")


if __name__ == "__main__":
    main()
