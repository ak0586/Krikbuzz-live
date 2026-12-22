# Krikbuzz Live: Production Plan (HLD + LLD)

## 1. Goals
| Area (points) | Target |
|---|---|
| Realtime (20) | 50 clients, every ball within 1 s, correct replay |
| AI (18) | Grounded commentary and answers, guardrails |
| Predictions (15) | Locking, scoring, no doubles |
| Engineering (15) | Contract + unit tests, docs, commits, UX |
| Live feed (12), Auth (10), Chat (10) | As specified |
| Bonus (+30) | PWA offline scorecard, wicket push, voice ask |

### Assumptions
- Public (no token): health, matches, balls, leaderboard, `/ws`. Token required: predictions, chat, ask. Admin only: simulate.
- "3 for the next one" means either adjacent bucket.
- Overs and innings are 1-based. Demo is a T20: 2 innings, 20 overs, 11 players a side, fictional teams and names.

## 2. HLD
```mermaid
flowchart LR
  U[Browser] --> C[Caddy: TLS, one origin]
  C --> W[Next.js]
  C --> A1[FastAPI 1]
  C --> A2[FastAPI 2]
  S[Simulator, single leader] --> P[(Postgres)]
  S --> R[(Redis)]
  R --> A1
  R --> A2
  A1 --> P
  A2 --> P
  R --> AI[AI worker]
  AI --> P
  AI --> L[LLM]
  AI --> R
```
- **API**: stateless; REST plus WebSocket hub. Each instance subscribes to `match:{id}` and fans out to its own sockets.
- **Simulator**: separate process, one ball every 2.5 s (the requirement is at least one per 3 s). Holds a Postgres advisory lock so only one is active; a standby takes over.
- **AI worker**: commentary and innings summaries, fully asynchronous.
- **Ball flow**: transaction (insert ball, update state, score predictions) → commit → publish → fan-out.
- **Hosting**: an always-on VM in or near India. No sleeping free tier.

## 3. Data model (Postgres)
| Table | Columns | Constraints |
|---|---|---|
| users | id, email, name, password_hash, role, created_at | unique lower(email); role in fan, admin |
| matches | id text, title, team_a, team_b, status | demo id = `demo` |
| players | id, match_id, team, name, batting_order, is_bowler | |
| match_state | match_id, cycle, innings, over, legal_balls, runs, wickets, striker_id, non_striker_id, bowler_id, next_seq, target, paused | one row per match |
| balls | match_id, seq, cycle, innings, over, ball, batter_id, bowler_id, runs_bat, extras, extra_type, is_legal, wicket_type, out_player_id, score_runs, score_wickets, score_legal_balls, commentary, commentary_source, created_at | PK (match_id, seq) |
| predictions | id, match_id, user_id, cycle, innings, over, bucket, points null, created_at | unique (match_id, user_id, cycle, innings, over) |
| chat_messages | id, match_id, user_id, text, created_at | index (match_id, created_at) |
| innings_summaries | match_id, cycle, innings, text, highlights jsonb | unique (match_id, cycle, innings) |
| push_subscriptions | user_id, endpoint, keys | unique endpoint |

`cycle` is essential: the demo loops, so innings 1 over 1 repeats. Never delete balls on loop. About 35,000 rows a day; monitor disk.

## 4. LLD

### 4.1 API
| Endpoint | Notes |
|---|---|
| GET /api/health | exactly `{"status":"ok"}` |
| POST /api/auth/signup, /login | `{token, user:{id,email,name,role}}`; duplicate email 409; bad login 401 |
| GET /api/matches | `{matches:[...]}` |
| GET /api/matches/:id | extra: snapshot (score, batters, bowler, run rate, last seq, open prediction) |
| GET /api/matches/:id/balls?since= | `{balls:[...]}`, all with seq > since, ascending; since defaults to 0; gzip |
| POST .../predictions | body `{innings, over, bucket}`; bucket is "0-5", "6-10" or "11+"; 409 if locked or duplicate |
| GET .../leaderboard | rank, name, points across all cycles |
| GET .../chat | extra: last 50 messages |
| POST .../chat | `{text}`, max 300 chars; 422 abuse; 429 rate limit |
| POST .../ask | `{question}` → `{answer}` |
| POST .../simulate | admin; `{action:"start"|"pause"|"step"}`; default step |

Admin is seeded from env by `make seed`. Read the role from the DB on protected requests.

Ball message:
```json
{"type":"ball","seq":421,"matchId":"demo","cycle":2,"innings":1,"over":4,"ball":3,
 "batter":"...","bowler":"...","runs":4,"extras":0,"extraType":null,"isLegal":true,
 "wicket":null,"score":{"runs":38,"wickets":1,"overs":"3.3","runRate":10.86},
 "commentary":null,"ts":"2026-01-01T00:00:00.000Z"}
```
Other WebSocket types: `commentary` (refers to `ballSeq`), `chat`, `prediction_window`, `leaderboard`, `summary`, `ping`. They have no `seq` field.

### 4.2 Cricket rules (pure functions, unit tested)
- Wide and no-ball add 1 penalty run and are not legal balls. Byes and leg byes are legal and count as extras.
- Overs = `legal//6 . legal%6`. Run rate = `runs*6/legal`, 0 when legal = 0.
- Rotate strike on odd runs run and at over end. New batter after a wicket. No bowler bowls two overs in a row.
- Innings ends at 10 wickets, 120 legal balls, or target passed. Then pause 15 s. After innings 2, `cycle += 1`; `seq` continues.
- Run-outs count as team wickets but not bowler wickets.

### 4.3 WebSocket and replay
`/ws?matchId=demo&since=N`
1. Accept and register the socket with a bounded live buffer (1000) **before** reading the DB.
2. Query balls with `seq > since` in chunks and send them in order. Without `since`, send live only.
3. Drain the buffer, skipping `seq <= last_sent`, then stay live.
4. If a live ball has `seq > last_sent+1` (Redis pub/sub can lose messages), fill the gap from the DB first.
5. On Redis reconnect, run the same gap fill for every socket.

One writer task per socket. Serialise each message once. A slow consumer whose queue fills is closed with 1013 and replays on reconnect. Ping every 20 s. Each ball is its own message.

Client: keep `lastSeq`; reconnect with backoff 0.5 to 8 s plus jitter; ignore `seq <= lastSeq`; reconnect on `online` and `visibilitychange`; load the snapshot first, then connect with its last seq.

### 4.4 Predictions
- The open target is only the next over that has not started. When the current over is the last of an innings, it is over 1 of the next; after innings 2 that belongs to `cycle+1`. The server resolves the cycle.
- An over starts at its first delivery, legal or not.
- Submit: transaction, `SELECT match_state FOR SHARE`, check the target, insert. The simulator uses `FOR UPDATE`, so a late prediction cannot slip in.
- Score when the over ends (all runs including extras) with `WHERE points IS NULL`, so it is idempotent. Exact 10, adjacent 3, else 0.
- An innings ending mid-over scores that over on runs made. A predicted over that never starts is void (0).

### 4.5 Chat and moderation
1. Redis sliding window (atomic Lua): 5 attempts per 10 s per user per match; else 429.
2. Local normalised blocklist (English, Hindi, Hinglish; leetspeak and repeated letters) → 422.
3. LLM classifier, JSON `{allowed, reason}`, 2 s timeout. Rejected → 422.
4. On LLM failure, allow messages that passed step 2 and log it. Document this trade-off.
5. Save, publish, broadcast. Rejected text is never broadcast.

### 4.6 AI
**Commentary**
- Trigger: new ball event; a sweep also picks up balls with null commentary from the last minute.
- Prompt gets only that ball's row. One line, max 140 chars.
- Validate: any number (digits or words) not present in the ball data, or unknown name → use a code template.
- Timeout 4 s, circuit breaker, template fallback. Store `commentary_source`.
- **Quota risk:** one ball per 2.5 s is about 24 requests a minute and 35,000 a day. Check the provider's limits before launch. Every ball must still get a line, so the template fallback is required.

**Ask the match**
1. LLM turns the question into JSON `{intent, params}` only. Intents: score, run_rate, top_scorer, top_wicket_taker, batter_stats, bowler_stats, last_over, boundaries, target, extras, unsupported.
2. Validate with Pydantic; match player names against the roster.
3. Fixed parameterised query (current cycle). No LLM-written SQL.
4. Code builds the answer from a template. The LLM never writes the number.
5. `unsupported`, unknown player or no data → polite refusal. Keyword router if the LLM is down.
6. Limit 10 questions a minute per user.

**Innings summary (G2):** code picks 3 highlights (best batter, best bowler, biggest over); LLM phrases them; same number check.

### 4.7 Frontend
| Route | Content |
|---|---|
| / | match list |
| /match/demo | server-rendered scoreboard, then tabs: Feed, Predict, Leaders, Chat, Ask |
| /login, /signup | auth |

- Server-render the snapshot with no caching so the score appears before hydration.
- Lazy load Chat, Leaders and Ask. Keep the first-load JS small and report its size.
- One `useMatchSocket` hook with a reducer. Show a connection badge. Cap the rendered feed at 200 balls.
- Targets (throttled mobile): LCP < 2 s, CLS < 0.1.
- Token in localStorage for this build; document the XSS trade-off.

### 4.8 Bonus
PWA with cached last scorecard marked "offline"; Web Push on wickets (VAPID, opt-in, remove dead subscriptions); voice Ask with Web Speech API and a typed fallback.

## 5. Scale: what breaks first at 100,000 fans
1. **Fan-out CPU and sockets** on API instances: add instances behind the load balancer, raise file limits, separate WS from REST.
2. **Reconnect storm** hitting Postgres: keep recent balls in a Redis/in-memory ring buffer, add jitter.
3. **Chat broadcast** (messages x fans): slow mode, batching, sampling, separate channel.
4. **DB connections**: PgBouncer. **Leaderboard**: Redis sorted set. **Bandwidth**: compact payloads.

Only build what the task needs; list the rest in the README.

## 6. Phases (stop after each)
| # | Build | Acceptance |
|---|---|---|
| 0 | Repo, Compose, CI, Makefile, `.env.example` | health returns ok through Caddy |
| 1 | Models, migrations, auth, roles, seed | contract tests; fan gets 403 on simulate |
| 2 | Rules engine, simulator, balls API | unit tests; totals equal sum of balls over a full cycle; one ball at least every 3 s |
| 3 | WebSocket hub, replay, Redis, 2 instances | 50-client test: p95 and max latency < 1 s; kill and reconnect with no gaps or duplicates |
| 4 | Predictions, leaderboard | concurrency tests for locking, doubles, rescoring |
| 5 | Chat, rate limit, moderation | 6th message 429; abuse 422; LLM-down test |
| 6 | Commentary, Ask, summary | tests with fake LLM: invented number rejected, injection refused, feed unaffected by 30 s LLM delay |
| 7 | Frontend | keyboard pass, all UI states, Lighthouse mobile report |
| 8 | Deploy, HTTPS, restart policies, backups, logs | load test against the live URL |
| 9 | Bonus, README, diagrams, walkthrough notes | each bonus works live |

In phase 2, also deploy a skeleton early to find hosting problems.

## 7. Walkthrough answers (keep in README)
- **Missed balls:** client sends last seq; server buffers live, replays from Postgres, then drains; gaps are refilled.
- **No invented stats:** LLM only classifies; code queries and writes numbers; commentary is validated with a template fallback.
- **100,000 fans:** section 5.
