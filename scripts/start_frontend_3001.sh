#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ROOT="${APP_ROOT:-$(cd "$SCRIPT_DIR/.." && pwd)}"
FRONTEND_PORT="${FRONTEND_PORT:-3001}"
FRONTEND_HOST="${FRONTEND_HOST:-0.0.0.0}"
FRONTEND_RUNTIME_DIR="${FRONTEND_RUNTIME_DIR:-$APP_ROOT/frontend_runtime}"
FRONTEND_PID_FILE="${FRONTEND_PID_FILE:-$APP_ROOT/logs/frontend_runtime.pid}"
FRONTEND_LOG_FILE="${FRONTEND_LOG_FILE:-$APP_ROOT/logs/frontend_runtime.log}"

if [ -n "${NODE_BIN:-}" ] && [ -x "$NODE_BIN" ]; then
  :
elif command -v node >/dev/null 2>&1; then
  NODE_BIN="$(command -v node)"
elif [ -x "/usr/bin/node" ]; then
  NODE_BIN="/usr/bin/node"
elif [ -x "/usr/local/bin/node" ]; then
  NODE_BIN="/usr/local/bin/node"
else
  NODE_BIN="$(find "$HOME/.vscode-server" -type f -name node -perm -111 2>/dev/null | sort -r | head -n 1 || true)"
fi

if [ -z "${NODE_BIN:-}" ] || [ ! -x "$NODE_BIN" ]; then
  echo "missing node runtime. Set NODE_BIN to an existing node executable." >&2
  exit 1
fi

mkdir -p "$APP_ROOT/logs"

if [ -f "$FRONTEND_PID_FILE" ]; then
  OLD_PID="$(cat "$FRONTEND_PID_FILE" || true)"
  if [ -n "$OLD_PID" ] && ps -p "$OLD_PID" >/dev/null 2>&1; then
    echo "frontend already running: pid=$OLD_PID"
    exit 0
  fi
fi

if command -v ss >/dev/null 2>&1 && ss -lntp 2>/dev/null | grep -q ":$FRONTEND_PORT "; then
  echo "port $FRONTEND_PORT is already in use"
  ss -lntp 2>/dev/null | grep ":$FRONTEND_PORT " || true
  exit 1
fi

if [ -f "$APP_ROOT/node_modules/next/dist/bin/next" ]; then
  NEXT_ENTRY="$APP_ROOT/node_modules/next/dist/bin/next"
elif [ -f "$FRONTEND_RUNTIME_DIR/node_modules/next/dist/bin/next" ]; then
  NEXT_ENTRY="$FRONTEND_RUNTIME_DIR/node_modules/next/dist/bin/next"
elif [ -f "$FRONTEND_RUNTIME_DIR/node_modules/next/package.json" ] && [ -f "$APP_ROOT/scripts/next_custom_server.js" ]; then
  NEXT_ENTRY=""
else
  echo "missing Next.js runtime. Expected node_modules in $APP_ROOT or $FRONTEND_RUNTIME_DIR" >&2
  exit 1
fi

if [ ! -d "$APP_ROOT/.next" ]; then
  echo "missing build output: $APP_ROOT/.next" >&2
  exit 1
fi

cd "$APP_ROOT"
if [ -n "$NEXT_ENTRY" ]; then
  HOSTNAME="$FRONTEND_HOST" \
  PORT="$FRONTEND_PORT" \
  NEXT_PUBLIC_API_BASE_URL="${NEXT_PUBLIC_API_BASE_URL:-http://10.88.88.51:8010}" \
  NEXT_PUBLIC_USE_MOCK="${NEXT_PUBLIC_USE_MOCK:-false}" \
  FRONTEND_RUNTIME_DIR="$FRONTEND_RUNTIME_DIR" \
  APP_ROOT="$APP_ROOT" \
  nohup "$NODE_BIN" "$NEXT_ENTRY" start -p "$FRONTEND_PORT" -H "$FRONTEND_HOST" > "$FRONTEND_LOG_FILE" 2>&1 &
else
  HOSTNAME="$FRONTEND_HOST" \
  PORT="$FRONTEND_PORT" \
  FRONTEND_HOST="$FRONTEND_HOST" \
  FRONTEND_PORT="$FRONTEND_PORT" \
  NEXT_PUBLIC_API_BASE_URL="${NEXT_PUBLIC_API_BASE_URL:-http://10.88.88.51:8010}" \
  NEXT_PUBLIC_USE_MOCK="${NEXT_PUBLIC_USE_MOCK:-false}" \
  FRONTEND_RUNTIME_DIR="$FRONTEND_RUNTIME_DIR" \
  APP_ROOT="$APP_ROOT" \
  nohup "$NODE_BIN" "$APP_ROOT/scripts/next_custom_server.js" > "$FRONTEND_LOG_FILE" 2>&1 &
fi
echo $! > "$FRONTEND_PID_FILE"

sleep 2
if ps -p "$(cat "$FRONTEND_PID_FILE")" >/dev/null 2>&1; then
  echo "frontend started: pid=$(cat "$FRONTEND_PID_FILE"), port=$FRONTEND_PORT"
else
  echo "frontend failed to start; tailing log"
  tail -n 80 "$FRONTEND_LOG_FILE" || true
  exit 1
fi
