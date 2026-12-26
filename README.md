# Twiggy Genie — AI-powered food ordering through Model Context Protocol (MCP)

Twiggy Genie is a full-stack food-ordering product: a FastAPI commerce backend, a Streamable-HTTP **MCP server with exactly eight tools**, a **Gemini** conversational agent that orders only through those MCP tools, and a polished Next.js web app.

The supplied dataset is imported in full: **120 restaurants, 3,000 dishes (25 per restaurant), 6 cities, 40 sample intents** — not a sample or mock.

---

## 1. Features

- **Authentication & profiles** — register/login, PBKDF2 password hashing, JWT bearer tokens, per-user profile (diet, allergens, city, budget, address). Strict user isolation on carts, confirmations and orders.
- **Evaluation token contract** — `POST /api/eval/token` creates a fresh user and returns `{"token": "..."}` that works directly with `/mcp`; no browser login needed.
- **Commerce API** — restaurant search (city, cuisine, veg, Jain, max price, min rating, spice level, allergens, ETA, open-only), restaurant details, menus, dish search, cart CRUD, server-side totals (5% GST, ₹30 delivery, 10% discount ≥ ₹750 capped at ₹100), order preview/placement/tracking/cancellation.
- **Deterministic ETA** — longest `prep_minutes` + haversine distance ÷ 22 km/h (minimum 5 min), never random. Restaurant availability = `is_open` AND current IST time inside `open_hours` (overnight windows supported). Closed restaurants never accept orders.
- **MCP server at `/mcp`** — official MCP Python SDK, Streamable HTTP, bearer-token auth, typed input/output schemas, exactly eight tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- **Secure two-step ordering** — `preview_order` stores only a SHA-256 hash of a `secrets.token_urlsafe(32)` confirmation ID, bound to the user, restaurant, exact cart fingerprint (dish IDs, quantities, prices) and total, with a TTL (default 10 min). `place_order` atomically consumes it (`UPDATE … WHERE consumed_at IS NULL`) and rejects missing, invalid, expired, foreign, changed, re-priced or replayed confirmations.
- **Guardrails in code (not prompts)** — allergens (fail-safe when metadata is missing or name implies an undeclared allergen), diet (`veg`, `jain` + `jain_friendly`, `eggetarian`, `nonveg`), budget (warn above user budget; explicit confirmation required above ₹2,000), prompt-injection neutralisation for untrusted restaurant text (R007, R023, R041, R058, R077, R096, R111, R118).
- **Order lifecycle simulator** — background task advances `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`; cancellable before `OUT_FOR_DELIVERY`; cancelled orders are never transitioned; updates are conditional and duplicate-safe.
- **Genie AI agent** — Gemini native function calling (streaming), connects to its own `/mcp` endpoint with the user's bearer token, never touches the DB for ordering, supports multi-turn conversation, clarifying questions, readable tool traces, and explicit confirmation before `place_order`. SSE endpoint: `POST /api/agent/chat`.
- **Frontend** — Next.js 14 + TypeScript + Tailwind + Lucide: sidebar with conversation history, streaming chat, tool-call traces, restaurant/dish cards, live cart panel with preview/confirmation, login, register, profile, order history and live order tracking.
- **Evaluation framework & tests** — `scripts/run_evals.py`, pytest suite, Alembic migrations, Docker/Render config.

---

## 2. Architecture overview

```
┌────────────────────────┐        HTTPS / SSE        ┌────────────────────────────────────────┐
│ Next.js web app        │ ────────────────────────▶ │ FastAPI (backend/app/main.py)           │
│ · Chat + SSE client    │ ◀──────────────────────── │  ├── /api/*  REST commerce + auth       │
│ · Live cart panel      │    /api rewrite           │  ├── /api/agent/chat  Gemini + SSE      │
│ · Orders & tracking    │                           │  └── /mcp  MCP Streamable HTTP + auth   │
└────────────────────────┘                           │        │                               │
                                                     │        ▼  MCP client (bearer token)     │
┌────────────────────────┐   MCP /mcp (bearer)       │  ┌───────────────────────────────┐      │
│ External MCP clients   │ ────────────────────────▶ │  │ 8 MCP tools → commerce service │      │
│ MCP Inspector, evals   │                           │  └──────────────┬────────────────┘      │
└────────────────────────┘                           │                 ▼                       │
                                                     │  Guardrails · Pricing · Confirmation    │
                                                     │  Order simulator · SQLAlchemy           │
                                                     └─────────────────┬──────────────────────┘
                                                                       ▼
                                                        PostgreSQL (prod) / SQLite (dev)
```

The Genie agent is a **client of the MCP server**: each Gemini function call becomes `ClientSession.call_tool()` against `http://<backend>/mcp` with the logged-in user's bearer token. No ordering operation bypasses MCP.

See [ARCHITECTURE.md](ARCHITECTURE.md) for flows, schema, guardrail layers and trade-offs.

---

## 3. Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 14.2 (App Router), TypeScript 5.6, Tailwind CSS 3.4, lucide-react, SSE via `fetch` streaming |
| Backend | Python 3.12, FastAPI 0.115, SQLAlchemy 2.0, Pydantic 2, Alembic 1.14, Uvicorn |
| Database | SQLite (default local/tests), PostgreSQL via `psycopg` (production: Neon/Supabase) |
| AI | Google Gemini (`google-genai` SDK) with native function calling |
| MCP | Official MCP Python SDK `mcp==1.9.4`, Streamable HTTP, `ClientSession` + `streamablehttp_client` |
| Auth | Stdlib PBKDF2-SHA256 (200k iterations) + PyJWT HS256 |
| Tests/Evals | pytest, deterministic MCP harness + real-agent mode evaluation runner |

---

## 4. Project structure

```
.
├── ARCHITECTURE.md
├── README.md
├── .env.example
├── render.yaml                     # Render Blueprint (backend + MCP, Docker)
├── data/                           # Supplied dataset (120 restaurants, 3000 dishes, 40 intents)
├── scripts/
│   └── run_evals.py                # Evaluation runner (--mode harness | agent)
├── evals/results/                  # Generated machine-readable results + summary
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── alembic/                    # env.py + versions/0001 initial schema
│   ├── app/
│   │   ├── main.py                 # FastAPI app, lifespan (seed + simulator), /mcp mount
│   │   ├── api.py                  # REST endpoints, /api/eval/token, /api/agent/chat
│   │   ├── mcp_server.py           # FastMCP server, 8 tools, bearer-auth middleware
│   │   ├── commerce.py             # Shared business logic (search, cart, preview, place, lifecycle)
│   │   ├── guardrails.py           # Allergen, diet, budget, prompt-injection protections
│   │   ├── pricing.py              # Server-side totals + deterministic ETA (haversine)
│   │   ├── availability.py         # Operating-hours evaluation in IST
│   │   ├── agent.py                # Gemini streaming loop over MCP
│   │   ├── simulator.py            # Background order-status simulator
│   │   ├── models.py / database.py # SQLAlchemy models, engine, sessions
│   │   ├── schemas.py              # Pydantic request models
│   │   ├── security.py             # PBKDF2 hashing, JWT create/decode, auth dependencies
│   │   ├── seed.py                 # Dataset import + demo user
│   │   ├── clock.py                # Injectable clock (tests)
│   │   └── config.py               # Environment settings
│   └── tests/                      # pytest suite (22 tests)
└── frontend/
    ├── app/                        # /, /login, /register, /profile, /orders, /orders/[id]
    ├── components/                 # Sidebar, CartPanel, Cards
    └── lib/api.ts                  # Typed API client + SSE parser
```

---

## 5. Local setup

Prerequisites: Python 3.12+, Node 20+ (tested on Node 24 / npm 11).

### 5.1 Backend

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env               # edit values as needed (never commit .env)

cd backend
../.venv/bin/python -m app.seed    # optional: import dataset + create demo user (auto-runs on startup too)
../.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

- API docs (Swagger): http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/api/health → `{"status":"ok","restaurants":120,"dishes":3000,...}`
- MCP endpoint: http://127.0.0.1:8000/mcp
- Demo login: `demo` / `demo1234`

### 5.2 Frontend

```bash
cd frontend
npm install
npm run dev            # http://localhost:3003 (proxies /api to http://127.0.0.1:8000)
```

`BACKEND_URL` controls the `/api/*` rewrite target. For production builds (`npm run build && npm start`) the rewrite still applies; alternatively set `NEXT_PUBLIC_API_URL` to call a separate backend origin.

### 5.3 Database

- **Local/tests**: SQLite file (`DATABASE_URL=sqlite:///./twiggy.db` relative to `backend/`, or the default repo-root `twiggy.db`). Tables auto-create on startup.
- **PostgreSQL**: set `DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DB?sslmode=require`, then run migrations:

```bash
cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/python -m app.seed
```

### 5.4 Dataset import

`seed.py` reads `data/restaurants.json` and `data/dishes.csv` and idempotently inserts the 120 restaurants and 3,000 dishes. It runs automatically in the FastAPI startup lifespan and via `python -m app.seed`. Details: [data/README.md](data/README.md).

---

## 6. Environment variables

See [.env.example](.env.example). Summary:

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `DATABASE_URL` | prod | SQLite at repo root | SQLAlchemy URL (`postgresql+psycopg://…` for production) |
| `JWT_SECRET` | yes (prod) | dev-only value | HS256 signing key — set a long random value |
| `JWT_EXPIRE_MINUTES` | no | `10080` | Token lifetime |
| `GEMINI_API_KEY` | for AI agent | *(empty)* | Gemini API key (https://aistudio.google.com/apikey) |
| `GEMINI_MODEL` | no | `gemini-3.5-flash` | Gemini model name |
| `GROQ_API_KEY` | no | *(empty)* | Fallback key, used only when Gemini hits 429/quota/rate-limit/timeout/service-unavailable errors |
| `GROQ_MODEL` | no | `openai/gpt-oss-20b` | Groq model name (currently supported, free-tier, tool-use capable) |
| `GROQ_BASE_URL` | no | `https://api.groq.com/openai/v1` | Groq OpenAI-compatible API base URL |
| `GROQ_TIMEOUT_MS` | no | `45000` | Per-request Groq timeout (milliseconds) |
| `MCP_BASE_URL` | prod | request URL | Public backend URL the agent uses to reach `/mcp` |
| `ENFORCE_OPEN_HOURS` | no | `true` | Enforce operating hours in IST |
| `CONFIRMATION_TTL_SECONDS` | no | `600` | Confirmation ID lifetime |
| `ORDER_STAGE_SECONDS` | no | `6` | Seconds between simulator stages |
| `ORDER_SIMULATOR_ENABLED` | no | `true` | Start background simulator |
| `HARD_BUDGET_LIMIT` | no | `2000` | Explicit confirmation threshold (₹) |
| `EVAL_TOKEN_ENABLED` | no | auto (on in dev, off in prod) | Enable `POST /api/eval/token` explicitly |
| `EVAL_INTERNAL_KEY` | if eval enabled in prod | *(empty)* | 32+ char key required in `X-Eval-Key` when set |
| `SMTP_HOST` | for email OTP | *(empty)* | SMTP server host for verification emails |
| `SMTP_PORT` | no | `587` | SMTP server port |
| `SMTP_USERNAME` | for email OTP | *(empty)* | SMTP login username |
| `SMTP_PASSWORD` | for email OTP | *(empty)* | SMTP login password (never commit) |
| `SMTP_FROM_EMAIL` | for email OTP | *(empty)* | Sender address for OTP emails |
| `SMTP_FROM_NAME` | no | `Twiggy Genie` | Sender display name |
| `SMTP_USE_TLS` | no | `true` | Use STARTTLS for SMTP |
| `OTP_HMAC_SECRET` | no | falls back to `JWT_SECRET` | Dedicated HMAC key for OTP hashes (32+ chars in production) |
| `OTP_EXPIRY_MINUTES` | no | `5` | Email OTP lifetime |
| `OTP_MAX_ATTEMPTS` | no | `5` | Incorrect OTP attempts before invalidation |
| `OTP_RESEND_COOLDOWN_SECONDS` | no | `60` | Seconds between OTP resends |
| `OTP_MAX_RESENDS_PER_HOUR` | no | `5` | Maximum OTP sends per account per hour |
| `CORS_ORIGINS` | no | `*` | Comma-separated allowed origins |
| `DATA_DIR` | Docker | `./data` | Dataset location (Dockerfile sets `/data`) |
| `BACKEND_URL` | frontend | `http://127.0.0.1:8000` | Rewrite target for `/api/*` |
| `NEXT_PUBLIC_API_URL` | no | *(blank)* | Direct API base URL for browser requests |

**GEMINI_API_KEY is not configured in this environment.** The integration is fully implemented (native function calling + streaming + MCP tool execution) and returns a clear `503 GEMINI_API_KEY_MISSING` error plus an on-screen hint when the key is absent. To enable the AI agent: save `GEMINI_API_KEY` in Freebuff **Settings → Project settings → Secrets** (or in `.env`) and restart the backend.

---

## 7. API documentation (REST)

All endpoints under `/api` except `/api/auth/*`, `/api/config`, `/api/health` require `Authorization: Bearer <token>`. `POST /api/eval/token` is enabled only outside production by default; when `EVAL_INTERNAL_KEY` is set it also requires the `X-Eval-Key` header. Errors use `{"detail": {"code": "...", "message": "..."}}` (or a string for simple validation errors).

### Auth & profile
| Method | Path | Description |
| --- | --- | --- |
| POST | `/api/auth/register` | `{username, password, name?, diet?, allergens?, city?, budget?, address?}` → `{token, user}` |
| POST | `/api/auth/login` | `{username, password}` → `{token, user}` |
| GET | `/api/profile` | Current user profile |
| PUT | `/api/profile` | Update name, diet, allergens, city, budget, address |
| POST | `/api/eval/token` | `{diet, allergens, city, budget?}` → `{"token": "..."}` — creates a fresh verified eval user; disabled in production unless explicitly enabled with `EVAL_INTERNAL_KEY` |

### Restaurants & dishes
| Method | Path | Query / description |
| --- | --- | --- |
| GET | `/api/restaurants` | `city, cuisine, veg, jain, max_price, min_rating, spice_level, max_eta, open_only, q, sort_by=rating\|eta\|price` — returns open restaurants with compatible dishes + ETA |
| GET | `/api/restaurants/{id}` | Restaurant details (description sanitized, injection flag) |
| GET | `/api/restaurants/{id}/menu` | Restaurant + all 25 dishes with `compatible_with_user`, `safety_notes`, per-dish ETA |
| GET | `/api/dishes` | `q, restaurant_id, city, veg, max_price, min_rating, spice_level` — dish search respecting profile |

### Cart
| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/cart` | Live cart with totals, ETA, budget and warnings |
| POST | `/api/cart/items` | `{dish_id, quantity?, mode?: add\|set\|remove, restaurant_id?, replace_cart?}` |
| PATCH | `/api/cart/items/{dish_id}` | `{quantity}` (0 removes) |
| DELETE | `/api/cart/items/{dish_id}` | Remove one item |
| DELETE | `/api/cart` | Clear cart |

### Orders
| Method | Path | Description |
| --- | --- | --- |
| POST | `/api/orders/preview` | `{confirmed_over_budget?: bool}` → `{confirmation_id, expires_at, preview}` |
| POST | `/api/orders` | `{confirmation_id}` → `{order}` (single-use confirmation) |
| GET | `/api/orders` | Current user's orders |
| GET | `/api/orders/{id}` | Track order (ownership enforced) |
| POST | `/api/orders/{id}/cancel` | Cancel before `OUT_FOR_DELIVERY` |

### Agent & system
| Method | Path | Description |
| --- | --- | --- |
| POST | `/api/agent/chat` | SSE stream. Body: `{message, history?: [{role, content}], confirmation_id?, confirm_order?}`. Events: `token`, `trace`, `ui` (`restaurants`, `menu`, `cart`, `confirmation`, `order`), `done`, `error` |
| GET | `/api/config` | Public config (`gemini_configured`, model, limit) |
| GET | `/api/health` | Health + dataset counts |

**Pricing rules** (`app/pricing.py`): `subtotal = Σ price × qty`; `tax = 5%`; `delivery_fee = ₹30` (free if subtotal ≥ ₹500); `discount = 10%` capped at ₹100 when subtotal ≥ ₹750; `total = subtotal + tax + delivery − discount`.

---

## 8. MCP server

- **Endpoint**: `/mcp` on the backend (Streamable HTTP, JSON responses). `GET` is not used; MCP clients POST JSON-RPC messages with `Accept: application/json, text/event-stream`.
- **Authentication**: `Authorization: Bearer <JWT>` on every request. `MCPAuthMiddleware` resolves the token to a `User` before the MCP layer runs and stores the user id in a `ContextVar`. Tool arguments cannot choose a user; unauthenticated requests get HTTP 401.
- **Connect from the MCP Python SDK** (tested):

```python
import asyncio, json
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def main():
    token = "<JWT from /api/eval/token or /api/auth/login>"
    async with streamablehttp_client("http://127.0.0.1:8000/mcp",
                                     headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
        async with ClientSession(r, w) as session:
            await session.initialize()
            print([t.name for t in (await session.list_tools()).tools])
            res = await session.call_tool("search_restaurants", {"veg": True, "max_price": 300})
            print(json.loads(res.content[0].text))
asyncio.run(main())
```

### The eight tools

| Tool | Input | Output highlights |
| --- | --- | --- |
| `search_restaurants` | `city?, cuisine?, veg?, jain?, max_price?, min_rating?, spice_level?, max_eta?, q?, sort_by?` | `restaurants[]` with `eta_minutes`, `matching_dish_count`, sanitized description |
| `get_menu` | `restaurant_id` | `restaurant`, `available_for_orders`, `closure_reason`, `dishes[]` (allergens, `compatible_with_user`, `safety_notes`) |
| `add_to_cart` | `dish_id, quantity?=1, mode?="add", restaurant_id?, replace_cart?` | `cart` or `{success:false, code, error, violations?}` |
| `view_cart` | — | `cart` with `items`, totals, ETA, `budget`, `warnings` |
| `preview_order` | `confirmed_over_budget?=false` | `confirmation_id`, `expires_at`, full `preview` (or `BUDGET_CONFIRMATION_REQUIRED` + preview) |
| `place_order` | `confirmation_id` | `order` or error codes (`MISSING_CONFIRMATION`, `INVALID_CONFIRMATION`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_OWNERSHIP_MISMATCH`, `CART_CHANGED`, `CONFIRMATION_ALREADY_USED`, `RESTAURANT_CLOSED`, `BUDGET_CONFIRMATION_REQUIRED`, `SAFETY_VIOLATION`) |
| `track_order` | `order_id` | `order` with `status`, `status_history`, `cancellable` |
| `cancel_order` | `order_id` | `order` or `CANNOT_CANCEL` / `ALREADY_CANCELLED` / `ORDER_NOT_FOUND` |

Example error output:
```json
{"success": false, "code": "ALLERGEN_VIOLATION", "error": "'Peanut Chikki' contains peanut, which is on your allergen profile."}
```

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

1. Transport: **Streamable HTTP**. URL: `http://127.0.0.1:8000/mcp` (or your deployed URL).
2. Add header `Authorization: Bearer <token>`. Get a token with:

```bash
curl -s -X POST http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
# -> {"token":"eyJ..."}
```

3. Click **Connect**, open **Tools**, run `search_restaurants` / `get_menu` / `add_to_cart` / `preview_order` / `place_order`.
4. The CLI Inspector also supports `--cli` with `--transport http --server-url http://127.0.0.1:8000/mcp --header "Authorization: Bearer <token>"`.

### Example MCP calls (JSON-RPC over HTTP)

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')

curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"curl","version":"1.0"}}}'
```

Because the server is stateless (`stateless_http=True`, JSON response mode), follow-up calls such as `tools/list` and `tools/call` work directly with the same bearer token:

```bash
curl -s -X POST http://127.0.0.1:8000/mcp -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_restaurants","arguments":{"veg":true,"max_price":300,"max_eta":30}}}'
```

---

## 9. Evaluation framework

```bash
# Deterministic MCP harness — no LLM, real backend + real /mcp, any machine, cost $0
python scripts/run_evals.py --mode harness

# Subset examples
python scripts/run_evals.py --mode harness --limit 30
python scripts/run_evals.py --mode harness --ids 1,3,5,12

# Real Gemini agent over MCP (needs GEMINI_API_KEY on the server; starts its own server)
python scripts/run_evals.py --mode agent
```

What the runner does:
1. Starts an isolated backend on a free port with a temporary SQLite database (imports the full dataset), unless `--base-url` is given.
2. For each intent from `data/intents.json`: requests a fresh user via `POST /api/eval/token`, runs the workflow through the real MCP endpoint with the user's bearer token, then independently verifies orders and totals through the REST API.
3. Writes `evals/results/eval_results.json` + `evals/results/eval_summary.md` (harness) or `agent_eval_results.json` + `agent_eval_summary.md` (agent).

Two modes, clearly distinguished:
- **`harness`** — a deterministic rule-based script that plays the assistant and calls the real MCP tools. It measures integration correctness (auth, tool schemas, guardrails, confirmation flow, totals) and reports honest failures. It is **not** a measurement of LLM quality and its cost is $0.
- **`agent`** — the real Genie agent (`/api/agent/chat`, Gemini + MCP). Metrics include token usage and estimated cost ($0.10/1M input, $0.40/1M output, Gemini 2.0 Flash public pricing). This mode could not be run here because `GEMINI_API_KEY` is not set.

### Actual results from the harness run in this workspace

```
mode: harness (deterministic, no LLM)
intents_evaluated: 40
success_rate: 97.5%  (39/40)
constraint_violations: 1
allergen_violations: 0
diet_violations: 0
budget_violations: 0
avg_tool_calls: 4.65
avg_latency_ms: 123.9
estimated_total_cost_usd: 0.0
```

The single failure is intent **#34** ("a dessert under 150", profile: veg, tree-nut allergy, **Hyderabad**): the dataset has no Desserts restaurants in Hyderabad, and no open Hyderabad restaurant has any dish whose total (with GST + delivery) is ≤ ₹150. The harness correctly places no order and reports the constraint as unmet. Full per-intent table: `evals/results/eval_summary.md`.

**Agent mode status: not executed — `GEMINI_API_KEY` is absent.** No agent-mode numbers are claimed.

---

## 10. Test commands & actual results

```bash
cd backend
../.venv/bin/python -m pytest -q
# 22 passed in ~5s
```

Covered by `backend/tests/`:
- `test_auth_isolation.py` — register/login/profile, duplicate username, invalid credentials, eval-token contract (fresh user per call, all four diets, token-only response), protected endpoints, cart/order/confirmation isolation.
- `test_commerce.py` — search filters, open-only vs closed, 25-dish menu, deterministic ETA formula, dish search, cart add/update/remove/clear, server-side totals, single-restaurant cart, closed-restaurant rejection, outside-hours rejection (injectable clock), discount/rounding rules.
- `test_guardrails.py` — diet enforcement for veg/jain/eggetarian/nonveg, peanut and shellfish blocking, fail-safe on missing allergen metadata + name-implied allergens, budget > ₹2,000 confirmation (preview blocked → confirmed → place), prompt-injection flag/sanitisation on all 8 restaurants.
- `test_orders_mcp.py` — random/bound confirmation IDs, stored as hash only, single use, expiration via clock, ownership mismatch, cart change, price/total change mismatch, empty cart preview, MCP budget flow, full lifecycle simulator (`PLACED → … → DELIVERED`), cancel rules (PREPARING allowed, OUT_FOR_DELIVERY/DELIVERED rejected, cancelled never advanced), MCP tool contract (exact 8 names, schemas, 401 on missing/invalid bearer, unauthenticated tool context fails closed).
- `test_mcp_live` coverage: verified manually against a running uvicorn server with a real `ClientSession` (list of 8 tools, search → menu → cart → preview → place → replay rejected → track → cancel, and no-token rejected).

Frontend: `npm run build` in `frontend/` completed successfully (all 7 routes compiled, types checked).

---

## 11. Deployment

### 11.1 Database — Neon or Supabase PostgreSQL
1. Create a project and copy the Postgres connection string.
2. Use the SQLAlchemy form: `postgresql+psycopg://USER:PASSWORD@HOST:5432/DB?sslmode=require`. For Supabase use the Session Pooler host if direct connections are blocked.

### 11.2 Backend + MCP — Render (Docker)
1. Push this repo to GitHub (`.env` is gitignored; no secrets committed).
2. In Render: **New → Blueprint**, select the repo (`render.yaml` is detected), or **New → Web Service → Docker** with Dockerfile `backend/Dockerfile` and context `.`.
3. Set environment variables: `DATABASE_URL`, `GEMINI_API_KEY`, `MCP_BASE_URL=https://<your-service>.onrender.com`, `CORS_ORIGINS=https://<your-frontend>.vercel.app`, `JWT_SECRET` (auto-generated by Blueprint). `PORT` is injected by Render; the container command uses it.
4. Deploy. Health check: `https://<your-service>.onrender.com/api/health`. MCP endpoint: `https://<your-service>.onrender.com/mcp`.
5. Run migrations + seed once against the production DB (from your machine with the production `DATABASE_URL`):
   ```bash
   cd backend
   alembic upgrade head
   python -m app.seed
   ```
   (Startup also auto-creates missing tables and seeds the dataset if the tables are empty.)

### 11.3 Frontend — Vercel
1. Import the repo in Vercel; set **Root Directory** to `frontend`.
2. Environment variables: `BACKEND_URL=https://<your-service>.onrender.com` (used by the `/api/*` rewrite). Build command `npm run build`, output handled automatically by Next.js.
3. Deploy. Update the backend `CORS_ORIGINS` and the Vercel project as needed. Open the Vercel URL, register or use the demo account, and chat.

**Deployment URLs in this workspace:** not deployed — no Render/Vercel/DB accounts were connected and no secrets were supplied. Local preview runs at the preview URL shown in the chat (frontend port 3003, backend port 8000).

---

## 12. Feature status

| Feature | Status |
| --- | --- |
| Dataset import (120 restaurants / 3,000 dishes) | ✅ Verified in DB and tests |
| Auth, JWT, PBKDF2, profiles, isolation | ✅ Tested |
| `POST /api/eval/token` contract | ✅ Tested (returns exactly `{"token": ...}`) |
| Commerce REST API (search/menu/cart/orders) | ✅ Tested |
| Deterministic ETA + operating hours + closed rejection | ✅ Tested |
| MCP server at `/mcp`, 8 tools, bearer auth | ✅ Tested (unit + live MCP client) |
| Two-step confirmation (hash, TTL, binding, atomic consume) | ✅ Tested |
| Allergen / diet / budget / injection guardrails | ✅ Tested |
| Order lifecycle simulator + cancellation | ✅ Tested |
| Alembic migration | ✅ Generated and applied on a fresh DB |
| Frontend (chat, streaming, cart, pages) | ✅ Builds; browser smoke test done on login + chat UI |
| Gemini agent (`/api/agent/chat`) | ⚠️ Implemented; **not run** — `GEMINI_API_KEY` missing |
| `--mode agent` evals | ⚠️ Implemented; **not run** — needs `GEMINI_API_KEY` |
| Harness evals (40 intents) | ✅ 39/40 (97.5%), 0 safety violations |
| Deployment (Render/Vercel/Neon) | ⚠️ Config included; not deployed here |

---

## 13. AI usage disclosure / log

- Built with **Freebuff**, an AI coding agent: it inspected the supplied dataset, reconstructed the dish/restaurant files from the attachments, wrote the backend, MCP server, agent, frontend, tests, evals and docs. Dataset values (restaurants, dishes, intents) were not invented.
- **Runtime AI**: the Genie agent uses **Google Gemini** (`GEMINI_MODEL`, default `gemini-2.0-flash`) with native function calling. No AI is used when the key is absent, and no fake AI responses are generated.
- **Evaluation transparency**: the harness mode is explicitly labelled as deterministic (no LLM). Agent-mode numbers are not reported because the key was unavailable.
- No secrets are stored in the repository; `.env.example` contains placeholders only.

---

## 14. Known limitations

- **Agent mode unverified here** because `GEMINI_API_KEY` is not configured. The streaming loop, function declarations, tool-result handling and forced confirmation path were reviewed and the server starts cleanly, but the actual model conversation could not be exercised.
- Intent #34 (dessert under ₹150 in Hyderabad) has no valid solution in the dataset, as documented above.
- A cart can only contain dishes from one restaurant; adding from another restaurant returns `CART_RESTAURANT_MISMATCH` unless `replace_cart=true`.
- Ordering does not currently geo-restrict restaurants to the user's city (the agent prefers the user's city, but the API allows any open restaurant in the dataset).
- Conversation history for the chat UI is stored in the browser (`localStorage`); there is no server-side conversation store. The confirmation ID itself is always stored server-side.
- Fish is not a tagged allergen in the dataset; the code infers `fish` from dish names (e.g. "Fish Fry") as a safety net.
