#!/bin/bash
# Restore PostgreSQL from a backup file — requires explicit confirmation
# Usage: ./restore.sh <backup-file.sql.gz> <CONFIRM_RESTORE=yes-destroy-data>
set -euo pipefail

COMPOSE_FILE="/opt/sjsg/deploy/oracle/docker-compose.oracle.yml"
BACKUP_FILE="${1:?Usage: restore.sh <backup.sql.gz> yes-destroy-data}"
CONFIRM="${2:-no}"

if [ "${CONFIRM}" != "yes-destroy-data" ]; then
  echo "ERROR: Pass 'yes-destroy-data' as second argument to confirm restore" >&2
  exit 1
fi

if [ ! -f "${BACKUP_FILE}" ]; then
  echo "ERROR: Backup file not found: ${BACKUP_FILE}" >&2
  exit 1
fi

SHA256=$(sha256sum "${BACKUP_FILE}" | awk '{print $1}')
echo "[restore] file=${BACKUP_FILE} sha256=${SHA256}"
echo "[restore] stopping API..."

docker compose -f "${COMPOSE_FILE}" stop api

echo "[restore] dropping and recreating database..."
docker compose -f "${COMPOSE_FILE}" exec -T postgres \
  psql -U "${POSTGRES_USER}" -c \
  "DROP DATABASE IF EXISTS ${POSTGRES_DB}; CREATE DATABASE ${POSTGRES_DB} OWNER ${POSTGRES_USER};"

echo "[restore] loading backup..."
gunzip -c "${BACKUP_FILE}" | docker compose -f "${COMPOSE_FILE}" exec -T postgres \
  psql -U "${POSTGRES_USER}" -d "${POSTGRES_DB}"

echo "[restore] restarting API..."
docker compose -f "${COMPOSE_FILE}" start api

echo "[restore] complete — verify /ready endpoint"
