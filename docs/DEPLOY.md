# Production Deployment Guide

## Prerequisites
- An always-on Linux VM in or near India (e.g. Mumbai region `ap-south-1` / `asia-south1`, 2 vCPU, 4 GB RAM, 30+ GB SSD — `balls` grows ~35,000 rows/day without deletion).
- DNS `A` record pointing `$DOMAIN` to the VM's public IP (ports `80` and `443` open).
- Docker + Docker Compose v2 installed.

## Environment Setup
1. Copy `.env.example` to `.env` on the VM (never commit `.env`).
2. Generate strong secrets for `JWT_SECRET`, `ADMIN_PASSWORD`, and `POSTGRES_PASSWORD`.
3. Set `CORS_ORIGINS=https://$DOMAIN`.
4. Set `LLM_PROVIDER=groq` (or `gemini`) and fill `GROQ_API_KEY` (or `GEMINI_API_KEY`), or leave `fake` for deterministic template fallback.

## Start Stack
```bash
DOMAIN=live.example.com docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose exec api1 alembic upgrade head
docker compose exec api1 python -m app.db.seed
```

Caddy automatically obtains and renews Let's Encrypt TLS certificates for `$DOMAIN`, enforces HSTS + CSP + security headers, logs JSON to stdout, and round-robins `/api/*` and `/ws*` across `api1` and `api2`.

## Automated Backups
Add a daily cron job on the VM:
```cron
0 3 * * * cd /opt/krikbuzz && ./scripts/backup.sh >> /var/log/krikbuzz-backup.log 2>&1
```

Restore example:
```bash
gunzip -c backups/krikbuzz_YYYYMMDDTHHMMSSZ.sql.gz | docker compose exec -T postgres psql -U krikbuzz krikbuzz
```

## Live Verification & Load Test
```bash
curl -sf "https://$DOMAIN/api/health"
WS_BASE_URL="wss://$DOMAIN/ws" HTTP_BASE_URL="https://$DOMAIN" python load/ws_loadtest.py
```

## Monitoring Notes
- Disk usage (Postgres `pgdata` volume grows continuously because `balls` never deletes on cycle loop).
- `docker compose logs -f --tail=50 api1 api2 simulator worker caddy` (all structured JSON with `max-size: 10m`, `max-file: 5` rotation).
