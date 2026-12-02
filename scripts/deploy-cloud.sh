#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

ENV_FILE=".env.cloud"
HEALTHCHECK_URL="${RESTORA_HEALTHCHECK_URL:-}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing deployment environment file: $ENV_FILE" >&2
  echo "Copy .env.cloud.example to .env.cloud and replace all placeholders." >&2
  exit 2
fi
if [[ -z "$HEALTHCHECK_URL" || "$HEALTHCHECK_URL" != https://* ]]; then
  echo "Set RESTORA_HEALTHCHECK_URL to the public HTTPS /api/health/ URL." >&2
  exit 2
fi
if grep -Eq 'replace-with-|replace-me|example\.com' "$ENV_FILE"; then
  echo "The deployment environment file still contains example values." >&2
  exit 2
fi

COMPOSE=(docker compose --env-file "$ENV_FILE" -f compose.cloud.yaml)
"${COMPOSE[@]}" config --quiet
"${COMPOSE[@]}" build web migrate

# Migrations complete before replacing the running application container.
"${COMPOSE[@]}" --profile deploy run --rm migrate
"${COMPOSE[@]}" up -d --no-build web

for attempt in $(seq 1 30); do
  if curl --fail --silent --show-error "$HEALTHCHECK_URL" >/dev/null; then
    echo "RESTORA deployment is healthy at $HEALTHCHECK_URL"
    exit 0
  fi
  sleep 5
done

echo "Deployment started, but the public HTTPS health check did not pass." >&2
"${COMPOSE[@]}" ps
exit 1
