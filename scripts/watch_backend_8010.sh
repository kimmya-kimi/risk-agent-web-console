#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=backend_env.sh
source "$SCRIPT_DIR/backend_env.sh"

WATCH_INTERVAL_SECONDS="${WATCH_INTERVAL_SECONDS:-30}"
WATCH_LOG_FILE="${WATCH_LOG_FILE:-$APP_ROOT/logs/backend_watchdog.log}"

echo "backend watchdog started at $(date '+%F %T'), interval=${WATCH_INTERVAL_SECONDS}s" >> "$WATCH_LOG_FILE"
while true; do
  if ! curl -fsS --connect-timeout 3 "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null 2>&1; then
    echo "backend unhealthy at $(date '+%F %T'), restarting" >> "$WATCH_LOG_FILE"
    "$SCRIPT_DIR/stop_backend_8010.sh" >> "$WATCH_LOG_FILE" 2>&1 || true
    "$SCRIPT_DIR/start_backend_8010.sh" >> "$WATCH_LOG_FILE" 2>&1 || true
  fi
  sleep "$WATCH_INTERVAL_SECONDS"
done
