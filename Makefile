.PHONY: dev test lint migrate seed loadtest

dev:
	docker compose up --build

test:
	cd backend && pytest
	cd frontend && npm test

lint:
	cd backend && ruff check . && mypy app tests
	cd frontend && npm run lint && npm run typecheck

migrate:
	docker compose exec api alembic upgrade head

seed:
	docker compose exec api python -m app.db.seed

loadtest:
	python load/ws_loadtest.py
