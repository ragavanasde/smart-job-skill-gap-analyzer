#!/bin/bash
# PostgreSQL daily backup → Oracle Object Storage
# Run as cron: 0 2 * * * /opt/sjsg/deploy/oracle/scripts/backup.sh >> /var/log/sjsg-backup.log 2>&1
set -euo pipefail

COMPOSE_FILE="/opt/sjsg/deploy/oracle/docker-compose.oracle.yml"
BACKUP_DIR="/opt/sjsg/backups"
DATE=$(date -u +%Y%m%d-%H%M%S)
FILE="${BACKUP_DIR}/sjsg-${DATE}.sql.gz"

mkdir -p "${BACKUP_DIR}"

echo "[backup] ${DATE} — starting"

# Dump via running postgres container
docker compose -f "${COMPOSE_FILE}" exec -T postgres \
  pg_dump -U "${POSTGRES_USER}" "${POSTGRES_DB}" \
  | gzip > "${FILE}"

SHA256=$(sha256sum "${FILE}" | awk '{print $1}')
echo "[backup] file=${FILE} sha256=${SHA256}"

# Upload to Oracle Object Storage using AWS CLI (boto3-compatible)
# Requires OCI_S3_ACCESS_KEY / OCI_S3_SECRET_KEY in environment
aws s3 cp "${FILE}" \
  "s3://${RESUME_S3_BUCKET}/backups/$(basename "${FILE}")" \
  --endpoint-url "${RESUME_S3_ENDPOINT_URL}" \
  --no-progress

echo "[backup] uploaded — done"

# Keep only last 7 local backups
ls -t "${BACKUP_DIR}"/sjsg-*.sql.gz | tail -n +8 | xargs -r rm --
