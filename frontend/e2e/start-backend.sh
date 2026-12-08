#!/usr/bin/env bash
# Start the backend in mock mode for the Playwright suite.
#
# Serves the built frontend from frontend/dist, so run `npm run build` first
# (the `pretest:e2e` npm script does this).
#
# Isolation rules:
#   - refuses to start when ARMPI_E2E_HARDWARE=1 is set;
#   - never inherits gateway/capture/teleop/SSH/ROS variables from the host;
#   - resolves the interpreter explicitly (STUDIO_PYTHON, then backend/.venv,
#     then python3) and verifies that `app` comes from this checkout;
#   - uses a per-run database under STUDIO_TEST_ROOT, not a fixed /tmp path;
#   - refuses an already-listening port instead of silently reusing a server.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PORT="${E2E_PORT:-18766}"

if [[ "${ARMPI_E2E_HARDWARE:-}" == "1" ]]; then
  echo "ERROR: ARMPI_E2E_HARDWARE=1 must not reach the offline launcher." >&2
  exit 2
fi

PYTHON="${STUDIO_PYTHON:-}"
if [[ -z "$PYTHON" ]]; then
  if [[ -x "${ROOT}/backend/.venv/bin/python" ]]; then
    PYTHON="${ROOT}/backend/.venv/bin/python"
  else
    PYTHON="$(command -v python3)"
  fi
fi
if ! "$PYTHON" - <<'PY'
import sys
try:
    import fastapi, uvicorn  # noqa: F401
except Exception as exc:  # pragma: no cover - environment check
    print(f"missing dependency: {exc}", file=sys.stderr)
    raise SystemExit(1)
PY
then
  echo "ERROR: $PYTHON cannot import fastapi/uvicorn; set STUDIO_PYTHON." >&2
  exit 2
fi
APP_FILE="$(PYTHONPATH="${ROOT}/backend" "$PYTHON" -c 'import app; print(app.__file__)')"
case "$APP_FILE" in
  "${ROOT}/backend/"*) ;;
  *)
    echo "ERROR: the interpreter resolves app from ${APP_FILE}, not ${ROOT}/backend." >&2
    exit 2
    ;;
esac

if [[ ! -f "${ROOT}/frontend/dist/index.html" ]]; then
  echo "ERROR: frontend/dist is missing; run 'npm run build' first" >&2
  exit 1
fi

# Refuse a port that is already in use: it may be a robot tunnel or an old
# backend, never a server this suite owns.
"$PYTHON" - "$PORT" <<'PY'
import socket
import sys

port = int(sys.argv[1])
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
    if sock.connect_ex(("127.0.0.1", port)) == 0:
        print(
            f"ERROR: 127.0.0.1:{port} is already listening; "
            "refusing to reuse it for the offline E2E suite.",
            file=sys.stderr,
        )
        raise SystemExit(2)
PY

TEST_ROOT="${STUDIO_TEST_ROOT:-${TMPDIR:-/tmp}}"
RUN_DIR="${TEST_ROOT}/e2e-${PORT}"
case "$RUN_DIR" in
  "${TEST_ROOT}"/*) rm -rf "$RUN_DIR" ;;
  *)
    echo "ERROR: refusing to clean a path outside STUDIO_TEST_ROOT: $RUN_DIR" >&2
    exit 2
    ;;
esac
mkdir -p "$RUN_DIR"
DB_PATH="${RUN_DIR}/studio.db"

# Explicit environment only: no gateway, capture, teleop, token, SSH or ROS
# variable from the operator shell reaches the mock backend.
exec env -i \
  PATH="${PATH}" \
  HOME="${HOME}" \
  LANG="${LANG:-C.UTF-8}" \
  TMPDIR="${TMPDIR:-/tmp}" \
  PYTHONUNBUFFERED=1 \
  PYTHONPATH="${ROOT}/backend" \
  ARMPI_MODE=mock \
  DB_PATH="${DB_PATH}" \
  BIND_HOST=127.0.0.1 \
  PORT="${PORT}" \
  FRONTEND_DIST="${ROOT}/frontend/dist" \
  ARMPI_URDF_PATH="${ROOT}/backend/tests/fixtures/armpi_ultra_test.urdf" \
  ARMPI_VISUAL_MODEL="${ROOT}/configs/visual_model.yaml" \
  E2E_POSE="${E2E_POSE:-}" \
  ${E2E_POSE:+ARMPI_MOTION_SCOPE=pose} \
  ${E2E_POSE:+ARMPI_TAKEOVER_ACK=I_AM_AT_THE_ROBOT_WITH_A_CLEAR_WORKSPACE} \
  "${PYTHON}" -m uvicorn app.main:create_app \
    --factory \
    --app-dir "${ROOT}/backend" \
    --host 127.0.0.1 \
    --port "${PORT}" \
    --log-level warning
