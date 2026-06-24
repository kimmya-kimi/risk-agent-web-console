#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=backend_env.sh
source "$SCRIPT_DIR/backend_env.sh"

curl -fsS --connect-timeout 3 "http://127.0.0.1:$BACKEND_PORT/health"
echo
