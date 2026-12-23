# Architecture — Krikbuzz Live

## 1. High-Level Diagram

```mermaid
flowchart LR
  U["Browser / PWA"] --> C["Caddy (Single Origin / TLS)"]
  C --> W["Next.js 15 Web"]
  C --> A1["FastAPI 1 (REST + WS)"]
  C --> A2["FastAPI 2 (REST + WS)"]
  S["Simulator (Single Leader)"] --> P[("PostgreSQL 16")]
  S --> R[("Redis 7 (Pub/Sub + Lua RL)")]
  R --> A1
  R --> A2
  A1 --> P
  A2 --> P
  R --> AI["AI Worker (Async)"]
  AI --> P
  AI --> L["LLM Chain: Groq → Cerebras → Gemini"]
  AI --> R
```

## 2. Components

| Service | Responsibility | Stateless? |
|---|---|---|
| **Caddy** | Single origin (`/` → `web`, `/api/*` & `/ws*` → round-robin `api1`/`api2`), TLS, gzip/zstd, HSTS/CSP/security headers | Yes |
| **Next.js (`web`)** | Server-rendered live match snapshot (`force-dynamic`), lazy-loaded tabs, single `useMatchSocket` reducer hook, PWA service worker | Yes |
| **FastAPI (`api1`, `api2`)** | REST API + WebSocket hub (`MatchHub`). Each instance subscribes to Redis `match:*` and fans out to its own sockets | Yes |
| **Simulator (`simulator`)** | Drives the always-live `demo` T20 match (1 ball every `2.5 s`, looping forever). Holds a Postgres session-level advisory lock on a dedicated connection so only one leader runs | Leader-elected |
| **AI Worker (`worker`)** | Async commentary (`big_moments`: 4s, 6s, wickets), 10 s sweep for missing commentary, G2 innings summaries, and VAPID Web Push wicket alerts | Yes |
| **PostgreSQL 16** | Durable source of truth for users, matches, players, balls, predictions, chat, summaries, and push subscriptions | Stateful |
| **Redis 7** | Pub/sub fan-out (`match:*`) and atomic Lua sliding-window rate limits (chat `5/10 s`, Ask `10/60 s`) | Ephemeral (AOF in prod) |

## 3. Data Model (PostgreSQL)

| Table | Key Columns | Constraints / Notes |
|---|---|---|
| `users` | `id` (UUID), `email`, `name`, `password_hash`, `role`, `created_at` | `UNIQUE lower(email)`; `CHECK role IN ('fan','admin')` |
| `matches` | `id` (text), `title`, `team_a`, `team_b`, `status` | Demo match id = `'demo'` |
| `players` | `id`, `match_id`, `team`, `name`, `batting_order`, `is_bowler` | Index `(match_id, team)` |
| `match_state` | `match_id`, `cycle`, `innings`, `over`, `legal_balls`, `runs`, `wickets`, `striker_id`, `non_striker_id`, `bowler_id`, `next_seq`, `target`, `paused` | One row per match; locked with `FOR UPDATE` (simulator) / `FOR SHARE` (predictions) |
| `balls` | `match_id`, `seq`, `cycle`, `innings`, `over`, `ball`, `batter_id`, `bowler_id`, `runs_bat`, `extras`, `extra_type`, `is_legal`, `wicket_type`, `out_player_id`, `score_runs`, `score_wickets`, `score_legal_balls`, `commentary`, `commentary_source`, `created_at` | Composite PK `(match_id, seq)`; `seq` never resets even when `cycle` increments |
| `predictions` | `id`, `match_id`, `user_id`, `cycle`, `innings`, `over`, `bucket`, `points`, `created_at` | `CHECK bucket IN ('0-5','6-10','11+')`; `UNIQUE (match_id, user_id, cycle, innings, over)` |
| `chat_messages` | `id`, `match_id`, `user_id`, `text`, `created_at` | Index `(match_id, created_at)` |
| `innings_summaries` | `match_id`, `cycle`, `innings`, `text`, `highlights` (JSONB) | Composite PK `(match_id, cycle, innings)` |
| `push_subscriptions` | `id`, `user_id`, `endpoint`, `keys` (JSONB) | `UNIQUE endpoint`; pruned on HTTP `404`/`410` |

`cycle` allows the demo match to loop forever without deleting `balls` or resetting `seq`.

## 4. Core Runtime Flows

1. **Ball Delivery (Commit-Before-Publish):**
   `simulator` acquires `FOR UPDATE` on `match_state` → runs pure `apply_delivery()` → inserts `Ball` → updates `MatchState` → scores completed over predictions (and voids unstarted overs on innings end) using `WHERE points IS NULL` → **commits Postgres** → publishes `ball` (and `prediction_window` / `leaderboard` when applicable) to Redis `match:{id}`.
2. **WebSocket Replay & Gap-Fill (`/ws?matchId=demo&since=N`):**
   Accept and register socket in `replaying=True` mode with a bounded `live_buffer` (`1000`) **before** querying Postgres → stream `seq > since` in `500`-row chunks → drain buffer skipping `seq <= last_sent_seq` → flip `replaying=False` synchronously. Any live sequence jump (`seq > last_sent_seq + 1`) or Redis reconnect triggers the same gap-fill path. Slow consumers (`QueueFull`) are closed with `1013` and replay on reconnect.
3. **Predictions Locking:**
   `POST .../predictions` takes `SELECT ... FROM match_state FOR SHARE`, computes the single next unstarted over using the exact same helper as `GET /api/matches/:id`, resolves `cycle` server-side, and inserts. Concurrent duplicates and late submissions return `409 Conflict`.
4. **Chat & Moderation:**
   Atomic Redis Lua sliding window (`5 / 10 s` → `429`) → local normalised blocklist (EN, Hindi Devanagari preserving matras, Hinglish, leetspeak, repeated chars → `422`) → LLM classifier (`2 s` timeout → `422`) → persist in Postgres → publish to Redis. Rejected text is never saved or broadcast.
5. **AI Grounding & Quota Switching:**
   - **Ask:** LLM only outputs `{intent, params}`; Pydantic validates; fixed parameterised SQL queries run on the current cycle (`run_out` excluded from bowler wickets); code builds the final answer string.
   - **Commentary & Summaries:** Async in `worker`, validated by `validate_grounded_text` (rejects invented digits and English number words), with deterministic template fallback and circuit breaker.
   - **Provider chain:** `groq → cerebras → gemini` (`COMMENTARY_MODE=big_moments` targets 4s, 6s, and wickets only). Proactive switching parses `x-ratelimit-remaining-requests*` headers and parks a provider once remaining `<= 2`.

## 5. Key Trade-Offs

| Decision | Trade-Off & Mitigation |
|---|---|
| **JWT in `localStorage`** | Matches the contract's `Authorization: Bearer` JSON token requirement. Mitigated with short TTL (60 min), plain-text rendering only (no `dangerouslySetInnerHTML`), and Caddy CSP headers. Production cookie alternative: `httpOnly; Secure; SameSite=Lax`. |
| **Chat moderation fail-open on LLM outage** | Keeps live fan chat available if external LLMs fail. Messages still pass rate limiting and the local normalised blocklist; every fallback is logged as a warning. |
| **Read-only PWA cache (`sw.js`)** | Matches the requirement for an offline scorecard without introducing an IndexedDB sync queue. Mutations fail fast offline rather than risking stale/locked predictions. |
| **Single-leader Postgres advisory lock** | Simple and safe without Zookeeper/etcd. Requires holding a dedicated connection outside the connection pool so leadership is never accidentally dropped. |
| **No `Idempotency-Key` on chat** | Predictions are protected by DB `UNIQUE`, and scoring by `WHERE points IS NULL`, but an automatic client retry of `POST .../chat` after a post-commit timeout could duplicate a message. |

## 6. What Breaks First at 100,000 Concurrent Fans

1. **WebSocket fan-out CPU & open file descriptors** → separate WS tier from REST, raise `ulimit -n`, scale stateless WS instances behind the load balancer.
2. **Reconnect storms hitting Postgres** → serve recent balls from a Redis Stream / in-memory ring buffer; keep client exponential backoff + jitter.
3. **Chat broadcast (`messages × fans`)** → slow mode, micro-batching (e.g. 200 ms), or channel sharding.
4. **Postgres connection exhaustion** → place PgBouncer in front of Postgres.
5. **Leaderboard aggregation** → maintain live totals in a Redis sorted set (`ZINCRBY`) backed by Postgres.
6. **Bandwidth** → keep ball payloads compact and compressed.
