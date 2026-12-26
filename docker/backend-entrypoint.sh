#!/bin/sh
set -eu

if [ "${ENVIRONMENT:-development}" = "production" ] && [ -z "${TRUSTED_PROXY_IPS:-}" ]; then
  echo "production requires TRUSTED_PROXY_IPS" >&2
  exit 78
fi

PORT_VALUE="${PORT:-8000}"
PROXY_ALLOWLIST="${TRUSTED_PROXY_IPS:-127.0.0.1/32}"
if [ "${R14_AUTO_MIGRATE:-false}" = "true" ]; then
  # Execute from the repository package root.  Direct script execution makes
  # /srv/app/scripts the first import path and hides the sibling app package.
  python -m scripts.deploy_bootstrap
fi
exec python -m uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT_VALUE}" \
  --proxy-headers \
  --forwarded-allow-ips "${PROXY_ALLOWLIST}" \
  --timeout-graceful-shutdown 15
