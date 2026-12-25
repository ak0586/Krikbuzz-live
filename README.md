# Krikbuzz Live

Real-time cricket match centre with live ball-by-ball updates, over predictions, fan chat with moderation, and grounded AI commentary / Q&A.

- **Live App:** https://krikbuzz-live-navy.vercel.app/
- **Backend API & WebSocket:** https://krikbuzz-api.duckdns.org (`wss://krikbuzz-api.duckdns.org/ws`)

## Architecture

```mermaid
flowchart LR
  U["Browser / PWA"] --> C["Caddy: single origin / TLS"]
  C --> W["Next.js Web"]
  C --> A1["FastAPI 1"]
  C --> A2["FastAPI 2"]
  S["Simulator: single leader"] --> P[("PostgreSQL")]
  S --> R[("Redis Pub/Sub & Rate Limits")]
  R --> A1
  R --> A2
  A1 --> P
  A2 --> P
  R --> AI["AI Worker"]
  AI --> P
  AI --> L["LLM: Cerebras / Groq / Gemini / Fake"]
  AI --> R
```

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 async + asyncpg, Alembic, Redis asyncio, native WebSockets.
- **Frontend:** Next.js 15 App Router, TypeScript strict, Tailwind CSS, PWA service worker, Web Speech API voice input.
- **Infra:** Docker Compose, Caddy reverse proxy (single origin for web, `/api`, `/ws`), 2 stateless API instances, Postgres 16, Redis 7.

## Project Structure

```text
krikbuzz-kit/
├── .env.example                 # Environment variable template (secrets, DB/Redis, LLM chain, VAPID)
├── .github/workflows/ci.yml     # GitHub Actions CI: backend ruff/mypy/pytest + frontend lint/types/build
├── Caddyfile                    # Local single-origin reverse proxy (/api, /ws -> api1 & api2; / -> web)
├── Caddyfile.prod               # Production HTTPS Caddyfile (auto TLS, HSTS, CSP, JSON logs, healthchecks)
├── docker-compose.yml           # Local stack: caddy, api1, api2, simulator, worker, web, postgres, redis
├── docker-compose.prod.yml      # Production overlay: restart always, Redis AOF, log rotation
├── Makefile                     # Common dev/test/lint/migrate/seed/loadtest commands
├── README.md                    # Architecture, setup, file map, API contract, walkthrough notes
├── AGENTS.md                    # Engineering rules and invariants for coding agents
├── docs/
│   ├── PLAN.md                  # Full HLD + LLD design plan and phase checklist
│   ├── PROBLEM.md               # Original problem statement & required contract
│   ├── DECISIONS.md             # Recorded design decisions and trade-offs
│   └── DEPLOY.md                # Production VM deployment, backups, and verification guide
├── load/
│   └── ws_loadtest.py           # 50-client live WebSocket latency & kill/reconnect replay load test
├── scripts/
│   └── backup.sh                # Compressed Postgres pg_dump backup script (retains last 14)
│
├── backend/                     # Python 3.12 + FastAPI backend, simulator, and AI worker
│   ├── Dockerfile               # Builds api1, api2, simulator, and worker image
│   ├── pyproject.toml           # Pinned dependencies + ruff/mypy/pytest config
│   ├── alembic.ini              # Alembic migration configuration
│   ├── alembic/
│   │   ├── env.py               # Async SQLAlchemy migration runner
│   │   ├── script.py.mako       # Migration file template
│   │   └── versions/
│   │       └── 0001_initial_schema.py  # All 9 Postgres tables, indexes, and constraints
│   ├── app/
│   │   ├── main.py              # FastAPI app factory, CORS/GZip middleware, hub lifespan, router wiring
│   │   ├── core/
│   │   │   ├── config.py        # Pydantic Settings loaded from environment variables
│   │   │   ├── logging.py       # Structured single-line JSON logger (UTC timestamps)
│   │   │   └── security.py      # Argon2id password hashing + HS256 JWT helpers
│   │   ├── db/
│   │   │   ├── base.py          # SQLAlchemy DeclarativeBase
│   │   │   ├── session.py       # Async engine & session factory
│   │   │   └── seed.py          # Idempotent seed for admin user + demo T20 match & 22 players
│   │   ├── models/              # SQLAlchemy ORM tables
│   │   │   ├── user.py          # users (unique lower(email), role in fan|admin)
│   │   │   ├── match.py         # matches, players, match_state
│   │   │   ├── ball.py          # balls (composite PK match_id, seq)
│   │   │   ├── prediction.py    # predictions (unique per user/cycle/innings/over)
│   │   │   ├── chat_message.py  # chat_messages
│   │   │   ├── innings_summary.py   # innings_summaries (G2 3-highlight summary)
│   │   │   └── push_subscription.py # push_subscriptions (Web Push opt-in)
│   │   ├── schemas/             # Pydantic v2 request/response contracts
│   │   │   ├── auth.py          # Signup, login, public user, auth token responses
│   │   │   ├── match.py         # Match list, detail snapshot, open prediction target
│   │   │   ├── ball.py          # Ball message & balls list response
│   │   │   ├── scorecard.py     # Batting, bowling, extras, innings scorecard response
│   │   │   ├── prediction.py    # Prediction submit, response, leaderboard entries
│   │   │   ├── chat.py          # Chat post & message list schemas
│   │   │   ├── ask.py           # Ask question & grounded answer schemas
│   │   │   └── simulate.py      # Admin simulate action (start|pause|step) schemas
│   │   ├── api/                 # Thin HTTP & WebSocket route handlers
│   │   │   ├── deps.py          # DB session, Bearer JWT auth, DB-verified admin guard
│   │   │   ├── health.py        # GET /api/health
│   │   │   ├── auth.py          # POST /api/auth/signup, /login
│   │   │   ├── matches.py       # GET /api/matches, /api/matches/:id
│   │   │   ├── balls.py         # GET /api/matches/:id/balls?since=
│   │   │   ├── scorecard.py     # GET /api/matches/:id/scorecard
│   │   │   ├── predictions.py   # POST /api/matches/:id/predictions, GET /leaderboard
│   │   │   ├── chat.py          # GET/POST /api/matches/:id/chat
│   │   │   ├── ask.py           # POST /api/matches/:id/ask
│   │   │   ├── simulate.py      # POST /api/matches/:id/simulate (admin only)
│   │   │   ├── push.py          # POST/DELETE /api/push/subscribe
│   │   │   └── ws.py            # WS /ws?matchId=<id>&since=<seq> (replay, buffer, gap-fill)
│   │   ├── services/            # Business logic & pure cricket domain rules
│   │   │   ├── cricket_rules.py     # Pure T20 rules engine (zero I/O: extras, strike, bowlers, cycles)
│   │   │   ├── prediction_rules.py  # Pure over window rollover & bucket scoring (10/3/0)
│   │   │   ├── auth_service.py      # Signup (forces fan role), login, user lookup
│   │   │   ├── match_service.py     # Match list & snapshot assembly
│   │   │   ├── ball_service.py      # Sequenced ball history queries
│   │   │   ├── scorecard_service.py # Full batting/bowling/extras aggregation from balls
│   │   │   ├── simulation_service.py # Transactional ball commit + scoring before Redis publish
│   │   │   ├── prediction_service.py # FOR SHARE locking, idempotent scoring & voiding, leaderboard
│   │   │   ├── rate_limit.py        # Atomic Redis Lua sliding-window rate limiter
│   │   │   ├── chat_service.py      # Rate limit -> moderation -> save -> publish chat
│   │   │   └── ask_service.py       # Fixed SQL queries + template answers for Ask intents
│   │   ├── realtime/
│   │   │   ├── redis_client.py  # Shared async Redis client
│   │   │   └── hub.py           # MatchHub Redis psubscribe fan-out & gap detection
│   │   └── ai/                  # LLM layer (never blocks live ball delivery)
│   │       ├── provider.py      # Fake, Cerebras, Groq, Gemini + proactive quota-switching chain
│   │       ├── grounding.py     # Rejects invented digits & English number words
│   │       ├── commentary.py    # Commentary generator, big_moments filter, circuit breaker, template
│   │       ├── moderation.py    # EN/HI/Hinglish/leetspeak blocklist + LLM classifier
│   │       ├── ask.py           # LLM intent classifier, injection guard, keyword fallback router
│   │       └── summary.py       # G2 3-highlight innings summary phrasing & validation
│   ├── simulator/
│   │   └── main.py              # Single-leader ball simulator holding Postgres advisory lock
│   ├── worker/
│   │   └── main.py              # Async AI worker (commentary, 10 s sweep, G2 innings summaries)
│   └── tests/                   # Automated pytest suite (29 tests)
│       ├── test_health.py           # Health contract check
│       ├── test_cricket_rules.py    # Pure rules unit tests + full-cycle totals equality
│       ├── test_phase1_contract.py  # Auth, roles (403 on simulate), matches contract
│       ├── test_phase2_balls_api.py # Admin step & balls?since= contract
│       ├── test_phase3_hub.py       # WS replay buffer, dedup, gap detection
│       ├── test_phase4_predictions.py # Locking, concurrency, idempotency, voiding
│       ├── test_phase5_chat.py      # Blocklist, LLM moderation, LLM-down fallback, 429/422
│       └── test_phase6_ai.py        # Grounding, injection, 30 s delay, fallback & big_moments
│
└── frontend/                    # Next.js 15 App Router (TypeScript strict, Tailwind CSS)
    ├── Dockerfile               # Multi-stage standalone production build (copies public/)
    ├── package.json             # Dependencies & npm scripts
    ├── tsconfig.json            # Strict TypeScript config
    ├── next.config.ts           # Standalone output config
    ├── tailwind.config.ts       # Tailwind theme scan paths
    ├── postcss.config.mjs       # PostCSS config
    ├── .eslintrc.json           # ESLint config
    ├── public/                  # Static & PWA assets
    │   ├── manifest.json        # PWA web app manifest
    │   ├── icon.svg             # App & notification icon
    │   └── sw.js                # Service worker (offline scorecard cache + Web Push handler)
    ├── app/                     # Next.js routes
    │   ├── globals.css          # Base styles, focus rings, reduced-motion support
    │   ├── layout.tsx           # Root layout (AuthProvider, PwaRegister, SiteHeader)
    │   ├── page.tsx             # / — server-rendered live match list
    │   ├── match/[id]/page.tsx  # /match/:id — force-dynamic SSR snapshot + MatchClient
    │   ├── login/page.tsx       # /login — auth form
    │   └── signup/page.tsx      # /signup — registration form
    ├── components/              # UI components
    │   ├── SiteHeader.tsx       # Top bar with brand & account actions
    │   ├── Scoreboard.tsx       # Live score, run rate, striker/bowler, connection badge, G2 summary
    │   ├── MatchClient.tsx      # ARIA keyboard tabs + lazy-loaded tab panels
    │   ├── FeedTab.tsx          # Ball-by-ball feed with outcome badges & commentary
    │   ├── ScorecardTab.tsx     # Live batting, extras & bowling tables (lazy-loaded)
    │   ├── PredictTab.tsx       # Over bucket picker (0-5, 6-10, 11+) & lock state
    │   ├── LeadersTab.tsx       # Live leaderboard table (lazy-loaded)
    │   ├── ChatTab.tsx          # Moderated fan chat composer & thread (lazy-loaded)
    │   ├── AskTab.tsx           # Grounded Ask Q&A + Web Speech Voice Ask (lazy-loaded)
    │   ├── PasswordInput.tsx    # Show/hide toggle, strength meter, requirements info popover
    │   └── PwaRegister.tsx      # Registers /sw.js on client mount
    └── lib/                     # Client utilities & realtime state
        ├── types.ts             # Shared TypeScript interfaces matching backend contract
        ├── api.ts               # Typed fetch helpers with Bearer auth & error parsing
        ├── auth.tsx             # AuthContext storing short-lived JWT in localStorage
        └── useMatchSocket.ts    # Single WS hook (useReducer, backoff+jitter, 200-ball cap)
```

## Quick Start

```bash
cp .env.example .env
docker compose up --build -d
docker compose exec api1 alembic upgrade head
docker compose exec api1 python -m app.db.seed
```

Open **http://localhost/** (match list) or **http://localhost/match/demo** (live match centre).

### PowerShell (Windows without `make`)
```powershell
docker compose up --build -d
docker compose exec -T api1 ruff check .
docker compose exec -T api1 mypy app simulator worker tests
docker compose exec -T api1 pytest
docker compose exec -T api1 python /tmp/ws_loadtest.py
```

## API Contract

| Method & Path | Auth | Notes |
|---|---|---|
| `GET /api/health` | Public | Returns `{"status":"ok"}` |
| `POST /api/auth/signup` | Public | Forces `role="fan"`; duplicate email `409` |
| `POST /api/auth/login` | Public | Returns `{token, user}`; bad creds `401` |
| `GET /api/matches` | Public | Returns `{matches:[...]}` |
| `GET /api/matches/:id` | Public | Snapshot + `openPrediction` + `lastSeq` |
| `GET /api/matches/:id/balls?since=` | Public | Ascending balls with `seq > since` (gzip) |
| `GET /api/matches/:id/scorecard` | Public | Batting, extras, and bowling tables for current cycle |
| `WS /ws?matchId=<id>&since=<seq>` | Public | Replay + gap-fill + live fan-out |
| `POST /api/matches/:id/predictions` | Bearer | `{innings, over, bucket}`; `409` locked/duplicate |
| `GET /api/matches/:id/leaderboard` | Public | Ranked totals across all cycles |
| `GET /api/matches/:id/chat` | Public | Last 50 messages chronologically |
| `POST /api/matches/:id/chat` | Bearer | `5 / 10 s` Lua limit (`429`); moderation (`422`) |
| `POST /api/matches/:id/ask` | Bearer | `{question}` → `{answer, intent}`; `10 / min` |
| `POST /api/matches/:id/simulate` | Admin | `{action: "start"|"pause"|"step"}`; fan gets `403` |
| `POST / DELETE /api/push/subscribe` | Bearer | Opt-in Web Push subscription (VAPID-ready) |

## Measured Verification Results

- **Backend tests:** `pytest` — **29 passed** (cricket rules, full-cycle totals, auth/roles, balls API, WS hub replay/gap-fill, prediction locking/concurrency/idempotency/voiding, chat rate limit/moderation/LLM-down, fake-LLM grounding/injection/30 s delay, `big_moments` filter, proactive quota fallback).
- **Static checks:** `ruff check .` (0 errors), `mypy app simulator worker tests` (74 source files, 0 errors).
- **50-client live WebSocket + reconnect test (`load/ws_loadtest.py` through Caddy across `api1` & `api2`):**
  ```text
  LIVE PASS: clients=50 min_balls=3 p50=8.6ms p95=9.7ms max=9.8ms
  RECONNECT PASS: clients=25 min_missed_plus_live=5 (0 gaps, 0 dups)
  ```
- **Frontend build:** `next build` clean; `/match/[id]` page JS is **6.49 kB** (`116 kB` First Load JS).

## Walkthrough Answers

### 1. How a reconnecting fan gets missed balls with no gaps or duplicates
1. The client stores `lastSeq` and reconnects to `/ws?matchId=demo&since=<lastSeq>` with exponential backoff (`0.5–8 s`) + jitter (also triggered on `online` and `visibilitychange`).
2. The server accepts and registers the socket in `replaying=True` mode with a bounded `live_buffer` (`1000`) **before** querying Postgres.
3. Missed balls (`seq > since`) are streamed from Postgres in `500`-row chunks.
4. The server drains `live_buffer`, skips any `seq <= last_sent_seq`, and flips `replaying=False` synchronously with no `await` so nothing slips between replay and live mode.
5. If a live ball ever jumps (`seq > last_sent_seq + 1`, e.g. Redis dropped a message) or Redis reconnects, the socket switches back to buffering mode and fills the gap from Postgres before emitting the newer ball.

### 2. How the AI is prevented from inventing stats
- **Ask the match:** The LLM only classifies `{intent, params}`. Pydantic validates the intent, code runs fixed parameterised SQLAlchemy queries on the current cycle (excluding `run_out` from bowler wickets), and code formats the answer string. The LLM never writes SQL or numbers.
- **Commentary & innings summaries:** Run asynchronously in a separate `worker` container with a `4 s` timeout, circuit breaker, and `10 s` sweep. Every output passes `validate_grounded_text` (rejects any digit *or* English number word like `"fifty"` not present in the ball/highlight data); failures fall back to deterministic code templates.
- **Non-blocking feed:** A ball is always committed to Postgres before publishing to Redis, and LLM calls never sit on the delivery path.

### 3. What breaks first at 100,000 concurrent fans
1. **Fan-out CPU and open file descriptors** on API instances → add stateless WS-dedicated instances behind a load balancer, raise `ulimit -n`, and separate WS traffic from REST.
2. **Reconnect storms hitting Postgres** → serve recent balls from a Redis Stream / in-memory ring buffer and keep randomized client reconnect jitter.
3. **Chat fan-out (`messages × fans`)** → enable slow mode, micro-batching (e.g. 200 ms), channel sharding, or sampling.
4. **DB connection exhaustion** → place PgBouncer in front of Postgres.
5. **Leaderboard recalculation** → maintain a Redis sorted set (`ZINCRBY`) with Postgres as source of truth.
6. **Bandwidth** → keep ball payloads compact and compressed.

## Key Design Trade-offs
See [docs/DECISIONS.md](docs/DECISIONS.md) (JWT in `localStorage` vs httpOnly cookie, chat moderation fail-open after blocklist on LLM outage, contract clarifications) and [docs/DEPLOY.md](docs/DEPLOY.md) for production HTTPS deployment and automated backups.

## Feature Status

| Requirement | Status | Notes |
|---|---|---|
| M1 Auth & roles (`fan` / `admin`) | Complete | Argon2id, HS256 JWT, signup forces `fan`, DB-verified `admin` |
| M2 Live feed & scorecard | Complete | Monotonic `seq`, exact overs/RR, full **Scorecard** tab (`GET .../scorecard`) |
| M3 Realtime + replay | Complete | 50-client test: `p95=9.7 ms`, `max=9.8 ms`; 25-client reconnect: 0 gaps/dups |
| M4 Predictions & leaderboard | Complete | `FOR SHARE` vs `FOR UPDATE` locking, `10/3/0` scoring, voiding, live board |
| M5 Fan chat & moderation | Complete | Redis Lua `5/10 s` (`429`), EN/HI/Hinglish blocklist + LLM moderation (`422`) |
| M6 AI commentary & Ask | Complete | Async worker, grounding validator, SQL-only Ask, `groq,cerebras,gemini` chain |
| M7 Product quality | Complete | Mobile-first `360px+`, SSR live score, ARIA tabs, loading/empty/error/offline states |
| G1 2 WS instances + Redis | Complete | `api1` + `api2` behind Caddy round-robin |
| G2 3-highlight innings summary | Complete | Stored in `innings_summaries`, rendered live in scoreboard |
| Bonus: PWA offline scorecard | Complete | `manifest.json`, `sw.js`, `icon.svg`, `Offline (cached)` indicator |
| Bonus: Voice "Ask the match" | Complete | Web Speech API (`en-IN`) + typed fallback |
| Bonus: Wicket Web Push | Complete | VAPID `/api/push/public-key`, opt-in **Wicket alerts** button, async `pywebpush` sender + `404`/`410` cleanup |

## Test Logins

- **Fan account:** Sign up directly in the UI at `/signup` (or `POST /api/auth/signup`) — signup always creates `role: "fan"`.
- **Admin account (for `POST /api/matches/:id/simulate`):** Seeded idempotently from `ADMIN_EMAIL`, `ADMIN_PASSWORD`, and `ADMIN_NAME` in `.env` via `python -m app.db.seed`. *(No real production credentials are committed to Git.)*

## AI Usage Log

- **Development tooling:** Built incrementally phase-by-phase (Phases 0–9) using an AI coding assistant in Antigravity following `docs/PLAN.md` and `AGENTS.md`. Every phase was reviewed, run, tested (`ruff`, `mypy`, `pytest`, 50-client WebSocket load test, Next.js build, and live Chrome browser verification), and committed separately in Conventional Commits style.
- **Runtime AI inside the app:** Uses `FallbackLLMProvider` (`groq → cerebras → gemini`) with `COMMENTARY_MODE=big_moments` (4s, 6s, wickets) and proactive `x-ratelimit-remaining-requests*` switching for commentary, chat moderation, Ask intent classification, and G2 innings summaries.

## Submission Summary (3 lines)

> Krikbuzz Live is a real-time cricket match centre where a single-leader simulator drives a looping T20 match (`demo`), commits every ball to PostgreSQL before publishing to Redis, and fans out over WebSockets across 2 FastAPI instances in under 10 ms. Reconnecting clients replay missed balls strictly by `seq` with zero gaps/duplicates, predictions lock with `FOR SHARE`/`FOR UPDATE`, and chat uses an atomic Redis Lua rate limit (`429`) plus blocklist + LLM moderation (`422`). Next, I would add a Redis Stream ring buffer for reconnect storms, `Idempotency-Key` retries on chat, and `httpOnly` cookie auth.

## Bonus Features Included
- **PWA offline scorecard:** `manifest.json`, `icon.svg`, and `sw.js` cache the app shell and latest match snapshot; scoreboard indicates `Offline (cached)`.
- **Voice "Ask the match":** Web Speech API button (`en-IN`) inside the Ask tab with automatic graceful fallback to typed input.
- **Web Push ready:** Opt-in `POST / DELETE /api/push/subscribe` backed by `push_subscriptions` and a service-worker `push` notification handler.
