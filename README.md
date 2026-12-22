# Krikbuzz Live

Real-time cricket match centre with live ball-by-ball updates, over predictions, fan chat with moderation, and grounded AI commentary / Q&A.

## Architecture

```mermaid
flowchart LR
  U[Browser / PWA] --> C[Caddy: single origin / TLS]
  C --> W[Next.js Web]
  C --> A1[FastAPI 1]
  C --> A2[FastAPI 2]
  S[Simulator: single leader] --> P[(PostgreSQL)]
  S --> R[(Redis Pub/Sub & Rate Limits)]
  R --> A1
  R --> A2
  A1 --> P
  A2 --> P
  R --> AI[AI Worker]
  AI --> P
  AI --> L[LLM: Fake / Groq / Gemini]
  AI --> R
```

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 async + asyncpg, Alembic, Redis asyncio, native WebSockets.
- **Frontend:** Next.js 15 App Router, TypeScript strict, Tailwind CSS, PWA service worker, Web Speech API voice input.
- **Infra:** Docker Compose, Caddy reverse proxy (single origin for web, `/api`, `/ws`), 2 stateless API instances, Postgres 16, Redis 7.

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
| `WS /ws?matchId=<id>&since=<seq>` | Public | Replay + gap-fill + live fan-out |
| `POST /api/matches/:id/predictions` | Bearer | `{innings, over, bucket}`; `409` locked/duplicate |
| `GET /api/matches/:id/leaderboard` | Public | Ranked totals across all cycles |
| `GET /api/matches/:id/chat` | Public | Last 50 messages chronologically |
| `POST /api/matches/:id/chat` | Bearer | `5 / 10 s` Lua limit (`429`); moderation (`422`) |
| `POST /api/matches/:id/ask` | Bearer | `{question}` → `{answer, intent}`; `10 / min` |
| `POST /api/matches/:id/simulate` | Admin | `{action: "start"|"pause"|"step"}`; fan gets `403` |
| `POST / DELETE /api/push/subscribe` | Bearer | Opt-in Web Push subscription (VAPID-ready) |

## Measured Verification Results

- **Backend tests:** `pytest` — **27 passed** (cricket rules, full-cycle totals, auth/roles, balls API, WS hub replay/gap-fill, prediction locking/concurrency/idempotency/voiding, chat rate limit/moderation/LLM-down, fake-LLM grounding/injection/30 s delay).
- **Static checks:** `ruff check .` (0 errors), `mypy app simulator worker tests` (70 source files, 0 errors).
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

## Bonus Features Included
- **PWA offline scorecard:** `manifest.json`, `icon.svg`, and `sw.js` cache the app shell and latest match snapshot; scoreboard indicates `Offline (cached)`.
- **Voice "Ask the match":** Web Speech API button (`en-IN`) inside the Ask tab with automatic graceful fallback to typed input.
- **Web Push ready:** Opt-in `POST / DELETE /api/push/subscribe` backed by `push_subscriptions` and a service-worker `push` notification handler.
