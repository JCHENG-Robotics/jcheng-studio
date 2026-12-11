#!/usr/bin/env bash
set -euo pipefail
scripts="$1"
port="$2"
shift 2
source "$scripts/../../config/piper_env.sh"
exec "$PIPER_PY" "$(dirname "$0")/piper_capture_trace.py" "$scripts/piper_web.py" \
    --host 127.0.0.1 --port "$port" --root "$PIPER_ROOT" --arms left \
    --left-wrist "$PIPER_WRIST_SERIAL" --right-wrist none --top "$PIPER_TOP_SERIAL" \
    --no-auto-convert "$@"
