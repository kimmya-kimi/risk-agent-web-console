#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=backend_env.sh
source "$SCRIPT_DIR/backend_env.sh"

if [ ! -f "$BACKEND_PID_FILE" ]; then
  echo "backend pid file not found"
  exit 0
fi

PID="$(cat "$BACKEND_PID_FILE" || true)"
if [ -z "$PID" ] || ! ps -p "$PID" >/dev/null 2>&1; then
  echo "backend not running"
  rm -f "$BACKEND_PID_FILE"
  exit 0
fi

kill "$PID"
for _ in 1 2 3 4 5; do
  if ! ps -p "$PID" >/dev/null 2>&1; then
    rm -f "$BACKEND_PID_FILE"
    echo "backend stopped: pid=$PID"
    exit 0
  fi
  sleep 1
done

echo "backend still running after SIGTERM, sending SIGKILL: pid=$PID"
kill -9 "$PID" || true
rm -f "$BACKEND_PID_FILE"
