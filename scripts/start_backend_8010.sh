#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=backend_env.sh
source "$SCRIPT_DIR/backend_env.sh"

if [ -f "$BACKEND_PID_FILE" ]; then
  OLD_PID="$(cat "$BACKEND_PID_FILE" || true)"
  if [ -n "$OLD_PID" ] && ps -p "$OLD_PID" >/dev/null 2>&1; then
    echo "backend already running: pid=$OLD_PID"
    exit 0
  fi
fi

if command -v ss >/dev/null 2>&1 && ss -lntp 2>/dev/null | grep -q ":$BACKEND_PORT "; then
  echo "port $BACKEND_PORT is already in use"
  ss -lntp 2>/dev/null | grep ":$BACKEND_PORT " || true
  exit 1
fi

cd "$APP_ROOT"
APP_ROOT="$APP_ROOT" \
RUNTIME_STORE_DIR="$RUNTIME_STORE_DIR" \
BACKEND_PORT="$BACKEND_PORT" \
BACKEND_CORS_ORIGINS="$BACKEND_CORS_ORIGINS" \
PYTHONPATH="$PYTHONPATH" \
nohup "$PYTHON_BIN" -m uvicorn backend.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT" > "$BACKEND_LOG_FILE" 2>&1 &
echo $! > "$BACKEND_PID_FILE"

sleep 2
if ps -p "$(cat "$BACKEND_PID_FILE")" >/dev/null 2>&1; then
  echo "backend started: pid=$(cat "$BACKEND_PID_FILE"), port=$BACKEND_PORT"
else
  echo "backend failed to start; tailing log"
  tail -n 80 "$BACKEND_LOG_FILE" || true
  exit 1
fi
