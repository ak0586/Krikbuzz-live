#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/krikbuzz_${TIMESTAMP}.sql.gz"

mkdir -p "${BACKUP_DIR}"
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-krikbuzz}" "${POSTGRES_DB:-krikbuzz}" \
  | gzip -9 > "${OUT_FILE}"

# Keep the 14 most recent backups
ls -1t "${BACKUP_DIR}"/krikbuzz_*.sql.gz | tail -n +15 | xargs -r rm --

echo "Backup written to ${OUT_FILE}"
