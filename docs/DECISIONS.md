# Architecture & Design Decisions

All non-obvious decisions, ambiguities resolved between `PROBLEM.md` and `PLAN.md`, and trade-offs are recorded here.

## D1. Phase 0 — Tooling & Runtime Versions
- **Backend Docker runtime:** `python:3.12-slim` (matches `AGENTS.md` requirement `Python 3.12+` and ensures stable prebuilt wheels for `asyncpg`, `pydantic`, and `argon2-cffi`).
- **Frontend Docker runtime:** `node:22-alpine` with Next.js App Router, TypeScript strict mode, and Tailwind CSS.
- **Makefile + Windows support:** `Makefile` provides the required targets (`dev`, `test`, `lint`, `migrate`, `seed`, `loadtest`). On Windows hosts without `make`, the same commands can be executed directly with `docker compose`, `python`, and `npm`.

## D2. API Contract Clarifications
- **`GET /api/matches`:** Returns `{"matches": [...]}`.
- **`GET /api/matches/:id/leaderboard`:** Returns `{"matchId": "<id>", "leaderboard": [{"rank": 1, "userId": "...", "name": "...", "points": 0}]}` across all cycles.
- **`GET /api/health`:** Returns exactly `{"status": "ok"}`.

## D3. Auth Token Storage Trade-off
- `PROBLEM.md` specifies Bearer JWT tokens returned by `/api/auth/signup` and `/api/auth/login`.
- The frontend stores the short-lived JWT in `localStorage` for this build. XSS risk is mitigated by rendering all user/AI text strictly as plain text (no raw HTML / `dangerouslySetInnerHTML`), short token TTL, and strict security headers at Caddy.

## D4. AI Moderation & Commentary Fallbacks
- Commentary runs asynchronously off the ball delivery path with a 4 s timeout, circuit breaker, number/name validation, and deterministic code-template fallback.
- Chat moderation runs rate limit (5 / 10 s via Redis Lua) → local normalised blocklist (English, Hindi, Hinglish, leetspeak) → LLM classifier (2 s timeout). On LLM failure, messages passing the blocklist are allowed and a structured warning is logged.
