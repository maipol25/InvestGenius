#!/usr/bin/env bash
# Automated daily backup for InvestGenius (supports both SQLite and Docker PostgreSQL).
# Install on VPS via crontab -e:
#   30 3 * * * /opt/investgenius/scripts/backup_db.sh >> /opt/investgenius/backups/backup.log 2>&1

set -euo pipefail

APP_DIR="${APP_DIR:-/opt/investgenius}"
BACKUP_DIR="${BACKUP_DIR:-${APP_DIR}/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
STAMP="$(date +%Y%m%d_%H%M%S)"

mkdir -p "${BACKUP_DIR}"

SQLITE_DB="${APP_DIR}/backend/data/investgenius.db"
PORTFOLIO_JSON="${APP_DIR}/backend/data/private_portfolio.json"

if [ -f "${SQLITE_DB}" ]; then
  if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 "${SQLITE_DB}" ".backup '${BACKUP_DIR}/investgenius_${STAMP}.db'"
  else
    cp "${SQLITE_DB}" "${BACKUP_DIR}/investgenius_${STAMP}.db"
  fi
  gzip -f "${BACKUP_DIR}/investgenius_${STAMP}.db"
  echo "[backup] SQLite snapshot saved -> ${BACKUP_DIR}/investgenius_${STAMP}.db.gz"
fi

if [ -f "${PORTFOLIO_JSON}" ]; then
  cp "${PORTFOLIO_JSON}" "${BACKUP_DIR}/private_portfolio_${STAMP}.json"
  echo "[backup] Portfolio JSON saved -> ${BACKUP_DIR}/private_portfolio_${STAMP}.json"
fi

if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' | grep -q '^investgenius-postgres$'; then
  docker exec investgenius-postgres pg_dump -U "${POSTGRES_USER:-investgenius}" "${POSTGRES_DB:-investgenius}" \
    | gzip > "${BACKUP_DIR}/postgres_${STAMP}.sql.gz"
  echo "[backup] PostgreSQL dump saved -> ${BACKUP_DIR}/postgres_${STAMP}.sql.gz"
fi

# Prune backups older than RETENTION_DAYS
find "${BACKUP_DIR}" -type f \( -name "*.gz" -o -name "*.json" \) -mtime "+${RETENTION_DAYS}" -delete
echo "[backup] Completed at ${STAMP} (retention: ${RETENTION_DAYS} days)"
