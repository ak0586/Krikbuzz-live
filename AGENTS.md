# AGENTS.md: Krikbuzz Live

Real-time cricket match centre with AI. `docs/PLAN.md` is the source of truth for design. Read it before any work.

## Stack (do not change without asking)
- Backend: Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 async + asyncpg, Alembic, redis-py asyncio, native WebSockets (no Socket.IO)
- Frontend: Next.js App Router, TypeScript strict, Tailwind
- Data: PostgreSQL (source of truth), Redis (pub/sub, rate limits, locks)
- LLM: Groq or Gemini behind `LLMProvider`; model names come from env
- Infra: Docker Compose, Caddy (one origin for web, `/api`, `/ws`)
- Use current stable library versions, pin them, commit lockfiles.

## Layout
`backend/app/{api,core,db,models,schemas,services,realtime,ai}`, `backend/{simulator,worker,tests,alembic}`, `frontend/{app,components,lib,tests}`, `load/`, `docs/`

## Workflow
1. Do one phase from PLAN.md at a time. State a short task list, implement, test, then stop and report.
2. A phase is done only when its acceptance checks pass. Show the commands run and their real output.
3. Never claim a test passed without running it. Never delete, skip or weaken a test to get green.
4. Small commits in Conventional Commits style (`feat:`, `fix:`, `test:`, `docs:`).
5. If the plan is ambiguous or wrong, ask. Record decisions in `docs/DECISIONS.md`.
6. Never run destructive commands (drop data, force push, `rm -rf` outside build folders) or deploy without approval.

## Invariants (never break)
- The required API contract keeps its exact paths, methods and field names.
- `seq` is a strictly increasing integer per match. It never resets, even when the demo loops.
- A ball is committed to Postgres before it is published.
- WebSocket clients get every ball after `since`, in order, with no gaps or duplicates.
- LLM calls never run in the path that creates or delivers a ball.
- The LLM never supplies a number to a user. Stats come from SQL/code.
- Roles are enforced on the server. Signup can never create an admin.
- Predictions: one per user per over, rejected once the over has started (enforced in a DB transaction).

## Code rules
- Routers are thin; business logic lives in `services/`; pure cricket rules have no I/O.
- Type hints everywhere; `ruff`, `mypy`, `pytest` must pass. Frontend: `eslint`, `tsc --noEmit`, tests, `next build`.
- No blocking calls inside async code.
- Errors use `{"detail": "..."}` with correct status codes (401, 403, 404, 409, 422, 429).
- UTC timestamps. Structured JSON logs. No passwords, tokens or keys in logs.

## Security
- Secrets only in env; keep `.env.example` updated; never commit `.env`.
- Argon2id passwords, short-lived JWT, strict CORS, input length limits, parameterised queries.
- Render chat and AI text as text, never as raw HTML.
- Treat chat messages and questions as untrusted LLM input.

## UI rules
Mobile first (360px up). Every data view has loading, empty, error and reconnecting states. Semantic HTML, visible focus, full keyboard use, `aria-live="polite"` for score updates, AA contrast, respect reduced motion.

## Commands (create these in a Makefile)
`make dev`, `make test`, `make lint`, `make migrate`, `make seed`, `make loadtest`
