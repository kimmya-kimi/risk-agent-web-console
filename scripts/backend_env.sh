#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export APP_ROOT="${APP_ROOT:-$(cd "$SCRIPT_DIR/.." && pwd)}"
export BACKEND_PORT="${BACKEND_PORT:-8010}"
export BACKEND_HOST="${BACKEND_HOST:-0.0.0.0}"
export RUNTIME_STORE_DIR="${RUNTIME_STORE_DIR:-$APP_ROOT/runtime_store}"
export BACKEND_CORS_ORIGINS="${BACKEND_CORS_ORIGINS:-http://10.88.88.51:3001}"

DEFAULT_PYTHON="/home/lambda/PycharmProjects/auto_data/venv/bin/python"
if [ -x "${PYTHON_BIN:-}" ]; then
  export PYTHON_BIN
elif [ -x "$DEFAULT_PYTHON" ]; then
  export PYTHON_BIN="$DEFAULT_PYTHON"
else
  export PYTHON_BIN="$(command -v python3)"
fi

export PYTHONPATH="$APP_ROOT/.pydeps_min:$APP_ROOT/.pydeps:$APP_ROOT:$APP_ROOT/backend${PYTHONPATH:+:$PYTHONPATH}"
export BACKEND_PID_FILE="${BACKEND_PID_FILE:-$APP_ROOT/logs/backend_runtime.pid}"
export BACKEND_LOG_FILE="${BACKEND_LOG_FILE:-$APP_ROOT/logs/backend_runtime.log}"

mkdir -p "$APP_ROOT/logs" "$RUNTIME_STORE_DIR"
