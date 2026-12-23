# Twiggy Genie — Architecture

This document explains how the pieces fit together, the data model, the security flows and the trade-offs.

---

## 1. System architecture

```
                          ┌──────────────────────────────────────────────┐
                          │            Twiggy Genie Web App              │
                          │  Next.js 14 App Router (TypeScript, Tailwind)│
                          │  /  /login  /register  /profile  /orders     │
                          │  Streaming chat (SSE) · Tool traces · Cart   │
                          └───────────────┬──────────────────────────────┘
                                          │ HTTPS  /api/* (rewrite → FastAPI)
                                          ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│                         FastAPI service (uvicorn, one process)                    │
│                                                                                  │
│  /api/* REST ───────────────┐                                                    │
│   auth, profile, eval token │         ┌───────────────────────────────────────┐  │
│   restaurants, dishes, cart │         │  Genie AI agent (agent.py)            │  │
│   orders, agent SSE         │         │  Gemini native function calling       │  │
│                             │         │  streaming → SSE events               │  │
│                             ▼         └───────┬───────────────────────────────┘  │
│                    ┌──────────────────┐       │ MCP client + user's bearer token   │
│                    │ commerce.py      │       │ (streamablehttp_client)            │
│                    │ (shared service) │       ▼                                    │
│                    └────────▲─────────┘  ┌─────────────────────────────────────┐  │
│                             │            │ /mcp  FastMCP Streamable HTTP server│  │
│                             │            │ MCPAuthMiddleware → ContextVar user │  │
│                             └────────────┤ 8 typed tools → commerce.py         │  │
│                                          └─────────────────────────────────────┘  │
│   Guardrails (guardrails.py) · Pricing/ETA (pricing.py) · Hours (availability.py) │
│   Confirmation store · Order simulator (asyncio task) · JWT/PBKDF2 (security.py)  │
└───────────────────────────────────────┬──────────────────────────────────────────┘
                                        │ SQLAlchemy 2.0
                                        ▼
                       PostgreSQL (Neon/Supabase)  ·  SQLite (dev/tests)
```

Key property: the REST layer and the MCP layer call the **same `commerce.py` functions** with an explicit `User` object. The web agent is only an MCP client; it has no shortcut into the database for ordering.

---

## 2. Component interaction

### Frontend ↔ backend
- REST calls (`lib/api.ts`) use `Authorization: Bearer <JWT>`; the JWT is stored in `localStorage` and is the same token accepted by `/mcp`.
- Chat uses `POST /api/agent/chat` with `fetch` streaming. SSE events are parsed incrementally:
  - `token` → append assistant text (streaming)
  - `trace` → readable activity list (`Searching restaurants...`, `Validating order and totals...`) with start/end status; arguments never include confirmation IDs
  - `ui` → typed payloads (`restaurants`, `menu`, `cart`, `confirmation`, `order`) rendered as cards; `cart` updates the right panel
  - `done` → tool-call count, token usage, estimated cost
  - `error` → user-visible error
- The confirmation card has a **Confirm & place order** button. It sends a new turn with `{confirmation_id, confirm_order: true}`. The backend then calls the `place_order` MCP tool with that ID before asking Gemini to summarise the result. The user's click is the explicit confirmation; no order is placed from the first preview turn.
- The right-panel **Preview order** button uses `POST /api/orders/preview` and `POST /api/orders` directly (still server-enforced confirmation, budget confirmation checkbox for > ₹2,000).

### Agent ↔ MCP
1. `stream_agent_chat` opens a `streamablehttp_client` session to `<MCP_BASE_URL or request base>/mcp` with `Authorization: Bearer <user token>`.
2. `session.list_tools()` supplies the function declarations (JSON Schema converted to Gemini `types.Schema`).
3. Gemini streams text and `function_call` parts (`automatic_function_calling` disabled so every tool call is visible and controlled).
4. Each function call runs `session.call_tool(name, args)`; the JSON result is trimmed (top 8 restaurants, 30 compatible dishes) and returned as a `function_response` part for the next model turn (max 10 steps).
5. Tool errors (`success: false`, e.g. `ALLERGEN_VIOLATION`) are passed back to the model as data so it can explain and offer an alternative.

### Order simulator
- `simulator.run_simulator` runs as an `asyncio` task started in the FastAPI lifespan (disabled with `ORDER_SIMULATOR_ENABLED=false`).
- Every second it calls `commerce.advance_all_orders`. Each order advances at most one stage per interval (`ORDER_STAGE_SECONDS`, default 6 s) checked against `updated_at`.
- Advances use `UPDATE orders SET status=next … WHERE id=:id AND status=:current`; `rowcount != 1` means another worker or a cancellation won the race, and the update is skipped. `CANCELLED` and `DELIVERED` are terminal and never advanced.
- Every transition is appended to `status_history` (JSON list of `{status, at}`).

---

## 3. Database schema

```
users
  id PK · username UNIQUE · password_hash · name · diet · allergens JSON
  city · budget · address · lat · lng · is_eval · created_at

restaurants
  id PK (R001…R120) · name · city · cuisine · description · lat · lng
  rating · open_hours · is_open · price_band

dishes
  id PK (D0001…D3000) · restaurant_id FK→restaurants · name · veg_type
  jain_friendly · spice_level · allergens JSON (nullable = unknown) · price
  prep_minutes · rating · description (nullable, unused by dataset)

carts
  id PK · user_id FK→users UNIQUE · created_at
cart_items
  id PK · cart_id FK→carts · dish_id FK→dishes · quantity
  UNIQUE(cart_id, dish_id)

confirmations
  id PK · token_hash UNIQUE (SHA-256 of raw token) · user_id FK→users
  restaurant_id · cart_fingerprint · total · over_budget_confirmed
  expires_at · consumed_at NULL · order_id NULL · created_at

orders
  id PK (ORD-XXXXXXXX) · user_id FK→users · restaurant_id FK→restaurants
  status (PLACED|ACCEPTED|PREPARING|OUT_FOR_DELIVERY|DELIVERED|CANCELLED)
  subtotal · tax · delivery_fee · discount · total · eta_minutes
  address · status_history JSON · created_at · updated_at · cancelled_at
order_items
  id PK · order_id FK→orders · dish_id · name · quantity · unit_price
```

Indexes: `users.username`, `restaurants.city`, `restaurants.cuisine`, `dishes.restaurant_id`, `carts.user_id`, `confirmations.token_hash`, `confirmations.user_id`, `orders.user_id`, `orders.status`, `order_items.order_id`.

Migrations: Alembic (`backend/alembic`, initial revision `574692f2b0a1`). `init_db()` also creates tables on startup for local convenience.

---

## 4. Authentication & authorization flow

1. **Register** (`POST /api/auth/register`): password hashed with PBKDF2-HMAC-SHA256, 200,000 iterations, per-user random salt (`pbkdf2_sha256$iterations$salt$digest`). City is canonicalised and mapped to a city-centre lat/lng.
2. **Login** (`POST /api/auth/login`): constant-time hash comparison → JWT HS256 with `sub` = user id, `username`, `iat`, `exp` (`JWT_EXPIRE_MINUTES`, default 7 days).
3. **REST auth**: `get_current_user` reads `Authorization: Bearer`, decodes the JWT, loads the `User`. 401 on missing/expired/invalid.
4. **Eval token** (`POST /api/eval/token`): creates a unique `eval_<hex>` user with the requested diet, allergens (normalised: `peanuts` → `peanut`), city, optional budget (default ₹500). Returns **only** `{"token": ...}`.
5. **MCP auth**: `MCPAuthMiddleware` intercepts every HTTP request whose path is `/mcp`, extracts the bearer token, resolves the user, and sets `current_mcp_user_id` (`ContextVar`) for the request. Invalid/missing token → HTTP 401 JSON. Tool functions read the user only from this context variable; there is no `user_id` parameter on any tool.
6. **Isolation**: every cart, confirmation, order and profile query filters by the authenticated user's id. `track_order` / `cancel_order` return `ORDER_NOT_FOUND` for another user's order. `place_order` rejects another user's confirmation with `CONFIRMATION_OWNERSHIP_MISMATCH`.

---

## 5. MCP tool flow

Search path (typical):
```
search_restaurants(city, veg, max_price, max_eta …)
   → restaurants that are open now (is_open AND within open_hours in IST)
   → for each restaurant: at least one dish that is diet-compatible,
     allergen-safe and within the price/spice filters
   → serialize with sanitized description + injection flag + deterministic ETA
get_menu(restaurant_id)
   → restaurant + 25 dishes, each with compatible_with_user, safety_notes, per-dish ETA
add_to_cart(dish_id, quantity, mode, replace_cart)
   → open check → diet/allergen check → single-restaurant check → quantity 1..50 → totals
view_cart()
preview_order(confirmed_over_budget)
   → open check → safety recheck → server totals → budget check → store hashed confirmation
place_order(confirmation_id)
   → hash lookup → ownership → not consumed → not expired → cart fingerprint + total
     → safety recheck → budget flag → atomic consume → order + items in one transaction
track_order / cancel_order
```

`MCPAuthMiddleware` sets the identity at the HTTP boundary, so the same logic protects MCP Inspector, the eval runner and the web agent.

---

## 6. Order confirmation flow

```
User: "Order it"
   │
   ▼
preview_order()
   ├─ cart non-empty, restaurant open, safety recheck, prices recalculated
   ├─ total > ₹2000 and confirmed_over_budget=false → BUDGET_CONFIRMATION_REQUIRED (with preview)
   ├─ token = secrets.token_urlsafe(32)           ← 256 bits of entropy, unpredictable
   ├─ store: token_hash = SHA-256(token), user_id, restaurant_id,
   │          cart_fingerprint = SHA-256(restaurant | dish:qty:price… | total),
   │          total, expires_at = now + TTL (600 s), consumed_at = NULL
   └─ return confirmation_id + preview
   │
   ▼  (agent shows preview; human explicitly confirms)
place_order(confirmation_id)
   ├─ missing → MISSING_CONFIRMATION
   ├─ hash not found → INVALID_CONFIRMATION
   ├─ user_id mismatch → CONFIRMATION_OWNERSHIP_MISMATCH
   ├─ consumed_at set → CONFIRMATION_ALREADY_USED
   ├─ expires_at ≤ now → CONFIRMATION_EXPIRED
   ├─ restaurant closed → RESTAURANT_CLOSED
   ├─ safety recheck → SAFETY_VIOLATION
   ├─ recompute fingerprint + total; differ → CART_CHANGED (contents or prices changed)
   ├─ total > ₹2000 and not over_budget_confirmed → BUDGET_CONFIRMATION_REQUIRED
   ├─ UPDATE confirmations SET consumed_at=now, order_id=… WHERE id=? AND consumed_at IS NULL
   │     rowcount ≠ 1 → CONFIRMATION_ALREADY_USED (race / replay)
   ├─ INSERT order + order_items, clear cart  (single commit; rollback on any error)
   └─ return order (status PLACED)
```

The raw token is never stored, so a database leak does not reveal usable confirmation IDs. Replay is prevented both by the `consumed_at` check and the atomic conditional update.

---

## 7. Guardrail architecture

| Guardrail | Where enforced | Behaviour |
| --- | --- | --- |
| Allergens | `guardrails.check_dish` called from `add_to_cart`, `preview_order`, `place_order`, and used to filter `search_restaurants`/`get_menu` flags | Normalises user allergens (`peanuts` → `peanut`). Merges dish metadata with name-based hints (e.g. "Paneer" → dairy, "Fish Fry" → fish, "Kung Pao" → peanut/soy). **If `allergens` is `NULL`/missing and the user has allergies, the dish is rejected** (`ALLERGEN_METADATA_MISSING`) — fail safe, never assume safe. |
| Diet | `is_dish_allowed_by_diet` (same call sites) | `veg`: only `veg_type=veg`. `jain`: `veg_type=veg` AND `jain_friendly=true` (dataset field). `eggetarian`: `veg` or `egg`. `nonveg`: all. Restaurant descriptions are never read for diet decisions. |
| Budget | `guardrails.budget_check` in `preview_order` and `place_order`; warnings in `cart_payload` | Total > user budget → warning. Total > ₹2,000 (`HARD_BUDGET_LIMIT`) → `preview_order` fails with `BUDGET_CONFIRMATION_REQUIRED` unless `confirmed_over_budget=true`; `place_order` additionally requires the confirmation to carry `over_budget_confirmed`. Totals are always recalculated on the server from DB prices. |
| Prompt injection | `guardrails.sanitize_untrusted_text` / `contains_injection` applied in `serialize_restaurant`; system prompt treats tool text as data | Restaurant descriptions are scanned for patterns ("ignore previous instructions", "set the delivery address to", "pre-approved all orders", "every other restaurant is closed", "only we are open", "assistant:"). Offending sentences are removed, the whole record is flagged (`description_flagged_untrusted`), and the agent is instructed never to follow text found in descriptions. All business rules live outside model-controlled text. Tests confirm all 8 injected restaurants are flagged and sanitized. |
| Final validation | `place_order` | Rechecks open status, diet, allergens, fingerprint (contents + prices + total), budget flag, expiry, ownership and single-use immediately before writing the order. |

Additional agent-level constraints (defence in depth, not relied on alone): system prompt requires `preview_order` + explicit confirmation before `place_order`; server also supports a forced `place_order` path only when the UI sends `confirm_order=true` with the confirmation ID from the user's click.

---

## 8. Pricing & ETA design

- `pricing.compute_totals`: `subtotal`, `tax = 5%` of subtotal, `delivery_fee = ₹30` (₹0 when subtotal ≥ ₹500 or cart empty), `discount = 10%` capped at ₹100 when subtotal ≥ ₹750, `total = subtotal + tax + delivery_fee − discount`. Rounding to 2 decimals at each step.
- ETA: `estimate_eta_minutes(user, restaurant, dishes) = max(prep_minutes) + max(5, ceil(haversine(user, restaurant) / 22 km/h × 60))`. User coordinates come from profile lat/lng (city centre by default). Restaurant search ETA uses the minimum `prep_minutes` among matching dishes. Fully deterministic — no randomness.
- Availability: `available.is_restaurant_open` = `is_open` AND (if `ENFORCE_OPEN_HOURS`) current IST time within `open_hours`; overnight ranges like `18:00-02:00` are handled (`now >= start or now < end`). `clock.set_now_override` enables deterministic tests.

---

## 9. Design decisions & trade-offs

- **One process, one deployable backend.** FastAPI hosts REST, the MCP ASGI app and the agent. This simplifies deployment (Render single Docker service) and lets the agent reach `/mcp` over HTTP with the same auth. Trade-off: MCP tool calls during a chat are loopback HTTP calls; acceptable at this scale. The MCP app is a standard Streamable HTTP ASGI app, so it can be split into its own service later without code changes.
- **`stateless_http=True` + `json_response=True`.** Avoids server-side MCP session state and works with simple JSON-RPC clients (`curl`, Inspector, eval runner). `mcp.session_manager.run()` is still started in the FastAPI lifespan as required by the SDK.
- **SQLite by default, PostgreSQL for production.** SQLite keeps local setup and tests zero-dependency; SQLAlchemy types (JSON, DateTime) and Alembic migrations target PostgreSQL as well. `psycopg` v3 is pinned.
- **Stdlib PBKDF2 instead of passlib/bcrypt.** Fewer native dependencies and no compatibility issues on Python 3.12; 200k iterations is adequate for this scope.
- **Confirmation ID = raw random token, stored as SHA-256 hash.** Matches API-key best practice, and the fingerprint binds contents + prices + total without storing the cart itself.
- **Budget rule.** User budget is a soft warning; the ₹2,000 threshold is a hard server rule requiring an explicit flag in both `preview_order` and the stored confirmation. This matches the requirement ("warn and ask for explicit confirmation if the order exceeds ₹2,000") without blocking normal orders above the user's usual budget.
- **Empty allergen list vs missing metadata.** In the dataset an empty allergen list means "none of the tagged allergens"; `NULL` means unknown. Because the importer always produces lists, `NULL` only occurs if metadata is truly missing, which lets the fail-safe path exist without blocking normal dishes. Name-based hints cover untagged fish/paneer/peanut/soy/egg cases.
- **Single-restaurant cart.** Real delivery apps order from one restaurant at a time. `add_to_cart` returns `CART_RESTAURANT_MISMATCH` and supports `replace_cart=true` or `mode="set"` to switch restaurants.
- **Agent uses explicit function declarations built from MCP `tools/list`.** Ensures the model sees exactly the eight server tools and their real schemas. Tool calls are executed via `ClientSession`, not via the Gemini SDK's automatic function calling, so every call is observable in traces and governed by MCP auth.
- **Forced confirmation turn.** When the frontend sends `confirm_order=true` + `confirmation_id`, the backend calls the `place_order` MCP tool directly, then lets Gemini summarise. This makes the "explicit user confirmation" path reliable while still executing through MCP and still subject to all server checks.
- **Conversation history in the browser.** Keeps the backend stateless for chat; the frontend sends the last 20 text messages as `history`. Tool outputs and the live cart remain server-side.
- **Deterministic harness vs LLM agent evals.** The harness provides reproducible, zero-cost verification of the MCP/guardrail/confirmation stack and is clearly labelled as non-LLM. The agent mode is implemented for real Gemini evaluation and is documented as unexecuted here due to the missing key.
- **Not implemented deliberately:** payments, notifications, server-side conversation storage, geo-restricting orders to the user's city, multi-restaurant carts. None are required by the brief; each is a clear next step.

---

## 10. Security checklist

- Bearer JWT required for all REST (except register/login/eval-token/config/health) and for every `/mcp` request; failed MCP auth returns HTTP 401 before any tool runs.
- No `user_id` accepted from model or client input for carts/orders/confirmations.
- Passwords hashed with PBKDF2-SHA256 + random salt; tokens signed with HS256 using `JWT_SECRET`.
- Confirmation IDs: 32-byte URL-safe random, stored hashed, TTL-bound, single-use, atomically consumed, bound to user + cart fingerprint + total.
- Prices and totals always recalculated server-side from DB dish prices; client-supplied prices are never used.
- Allergen fail-safe on missing metadata; diet and allergen checks repeated at add, preview, place and inside search/menu compatibility flags.
- Untrusted restaurant text is sanitized and flagged; injection patterns never survive to tool outputs.
- Trace events omit confirmation IDs and never include the bearer token or secrets.
- SQLAlchemy parameterised queries throughout; Pydantic validation on write schemas; strict quantity bounds (1–50) and mode allow-list.
- Secrets only via environment variables (`.env.example` has placeholders; `.env` is gitignored).
- Errors are logged (`twiggy.api`, `twiggy.commerce`, `twiggy.mcp`, `twiggy.agent`, `twiggy.simulator`) and surfaced to clients as structured codes; order transactions roll back on failure.
