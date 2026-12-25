"""Deterministic fast path for greetings and small talk.

A plain "Hi" does not need restaurant search, MCP tools or an LLM round trip.
Answering it deterministically removes the whole Gemini + MCP setup from the
critical path (~2s of fixed latency plus a 1.4k-token prompt) while keeping
every commerce rule untouched: this path never touches the database, never
calls a tool and cannot place or modify an order.

The classifier is deliberately conservative: anything that mentions food,
money, an order, a question or a concrete request falls through to the agent.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Tokens that mean "this is a real request, use the agent".
_COMMERCE_HINT = re.compile(
    r"order|menu|cart|dish|food|eat|hungry|meal|breakfast|lunch|dinner|snack"
    r"|restaurant|cuisine|biryani|pizza|burger|thali|curry|dosa|noodle|rice|soup"
    r"|price|cost|cheap|budget|rupee|rs|inr|bill|total|expensive|discount|offer"
    r"|veg|nonveg|non-veg|jain|vegan|egg|allerg|peanut|dairy|gluten|spice|spicy"
    r"|deliver|eta|address|pin|track|cancel|confirm|checkout|pay|reorder|again"
    r"|restaurant|open|close|near|city|mumbai|delhi|bengaluru|bangalore|chennai"
    r"|hyderabad|pune|kolkata|recommend|suggest|find|show|search|want|need|help"
    r"|recommendation",
    re.I,
)

_GREETING = re.compile(
    r"^(?:hi+|hey+|hello+|hii+|yo|hola|howdy|namaste|namaskar|greetings"
    r"|good\s+(?:morning|afternoon|evening|day)|gm)"
    r"(?:\s+(?:there|genie|twiggy|bot|buddy|friend|ya))?$",
    re.I,
)

_THANKS = re.compile(
    r"^(?:thanks|thank\s+you|thanx|thx|ty|cheers|much\s+appreciated"
    r"|perfect|great|awesome|cool|nice|got\s+it|alright|ok|okay|sure)"
    r"(?:\s+(?:a\s+lot|so\s+much|genie|twiggy|there))?$",
    re.I,
)

_FAREWELL = re.compile(
    r"^(?:bye+|goodbye|good\s+bye|see\s+ya|see\s+you|later|good\s+night|gn"
    r"|that'?s\s+all|thats\s+all|no\s+thanks|nothing\s+else)$",
    re.I,
)

_PUNCT = re.compile(r"[!.…,;:~*_\"'`()\[\]{}]+$")
_EMOJI = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+")
_MAX_WORDS = 5


@dataclass(frozen=True)
class FastReply:
    """A canned reply that can be streamed without any Gemini or MCP work."""

    kind: str
    chunks: tuple[str, ...]
    text: str


def normalize(text: str) -> str:
    """Lowercase, strip emoji/punctuation and collapse whitespace."""
    cleaned = _EMOJI.sub(" ", text or "").replace("\u2019", "'")
    cleaned = re.sub(r"^please\s+", "", cleaned.strip(), flags=re.I)
    cleaned = _PUNCT.sub("", cleaned.strip())
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def classify(text: str | None) -> FastReply | None:
    """Return a canned reply for a pure greeting/acknowledgement, else ``None``."""
    raw = (text or "").strip()
    if not raw or len(raw) > 80:
        return None
    # A question, a number or any concrete ask needs the real agent.
    if "?" in raw or "₹" in raw or any(ch.isdigit() for ch in raw):
        return None
    if _COMMERCE_HINT.search(raw):
        return None

    normalized = normalize(raw)
    if not normalized or len(normalized.split()) > _MAX_WORDS:
        return None

    if _GREETING.match(normalized):
        return FastReply(kind="greeting", chunks=(), text="")
    if _THANKS.match(normalized):
        return FastReply(kind="thanks", chunks=(), text="")
    if _FAREWELL.match(normalized):
        return FastReply(kind="farewell", chunks=(), text="")
    return None


def _first_name(user) -> str:
    name = (getattr(user, "name", "") or "").strip()
    if not name or name.lower() == "eval user":
        return ""
    return name.split(" ")[0]


def build_reply(kind: str, user) -> FastReply:
    """Personalise the canned answer with the authenticated profile."""

    name = _first_name(user)
    hello = f"Hi {name}!" if name else "Hi!"

    if kind == "thanks":
        text = (
            "You're welcome! Anything else I can help with — a dish, your cart, "
            "or an order status?"
        )
    elif kind == "farewell":
        text = "Anytime! Ping me whenever you're hungry."
    else:
        diet = (getattr(user, "diet", "") or "").strip()
        city = (getattr(user, "city", "") or "").strip()
        budget = getattr(user, "budget", None)
        tastes = []
        if diet:
            tastes.append(f"{diet} food")
        if city:
            tastes.append(f"in {city}")
        where = " ".join(tastes)
        budget_note = f" within your usual ₹{int(budget)} budget" if budget else ""
        if where:
            text = (
                f"{hello} I can find {where}{budget_note}, show menus, build your "
                "cart and place an order once you confirm the preview."
            )
        else:
            text = (
                f"{hello} I can search restaurants, show menus, build your cart and "
                "place an order once you confirm the preview."
            )
        text += " What are you in the mood for?"

    # Stream a few words at a time so the reply renders progressively. Each chunk
    # keeps its trailing space so plain concatenation reproduces ``text``.
    words = text.split(" ")
    chunks = [" ".join(words[i : i + 6]) for i in range(0, len(words), 6)]
    chunks = [chunk + " " for chunk in chunks[:-1]] + [chunks[-1]]
    return FastReply(kind=kind, chunks=tuple(chunks), text=text)
