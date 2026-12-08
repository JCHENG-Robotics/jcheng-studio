#!/usr/bin/env bash
# Start the backend in hardware (read-only) mode for the gated Playwright run.
#
# This is NOT the offline entry point. It requires the explicit hardware switch
# ARMPI_E2E_HARDWARE=1 and never runs as part of CI or the offline gate.
#
# Required environment:
#   ARMPI_E2E_HARDWARE=1
#   ARMPI_GATEWAY_URL       e.g. http://<robot-host>:8765
#   ARMPI_GATEWAY_TOKEN_FILE path on this host containing the shared token
#
# The token is read into ARMPI_GATEWAY_TOKEN and never printed or placed on a
# command line. This script only starts a local backend; it does not start the
# robot gateway or any ROS node.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PORT="${E2E_HARDWARE_PORT:-8767}"

if [[ "${ARMPI_E2E_HARDWARE:-}" != "1" ]]; then
  echo "ERROR: this launcher requires ARMPI_E2E_HARDWARE=1 (explicit hardware run)." >&2
  exit 2
fi
: "${ARMPI_GATEWAY_URL:?set ARMPI_GATEWAY_URL to the read-only gateway}"
: "${ARMPI_GATEWAY_TOKEN_FILE:?set ARMPI_GATEWAY_TOKEN_FILE to a readable token file}"

PYTHON="${STUDIO_PYTHON:-}"
if [[ -z "$PYTHON" ]]; then
  if [[ -x "${ROOT}/backend/.venv/bin/python" ]]; then
    PYTHON="${ROOT}/backend/.venv/bin/python"
  else
    PYTHON="$(command -v python3)"
  fi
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
if [[ ! -r "${ARMPI_GATEWAY_TOKEN_FILE}" ]]; then
  echo "ERROR: token file is not readable: ${ARMPI_GATEWAY_TOKEN_FILE}" >&2
  exit 1
fi

TEST_ROOT="${STUDIO_TEST_ROOT:-${TMPDIR:-/tmp}}"
RUN_DIR="${TEST_ROOT}/e2e-hardware-${PORT}"
case "$RUN_DIR" in
  "${TEST_ROOT}"/*) rm -rf "$RUN_DIR" ;;
  *)
    echo "ERROR: refusing to clean a path outside STUDIO_TEST_ROOT: $RUN_DIR" >&2
    exit 2
    ;;
esac
mkdir -p "$RUN_DIR"
DB_PATH="${RUN_DIR}/studio.db"
ARMPI_GATEWAY_TOKEN=$(cat "${ARMPI_GATEWAY_TOKEN_FILE}")

# Explicit environment only. Hardware motion, system intent and replay stay
# off: this launcher is for the read-only hardware spec.
exec env -i \
  PATH="${PATH}" \
  HOME="${HOME}" \
  LANG="${LANG:-C.UTF-8}" \
  TMPDIR="${TMPDIR:-/tmp}" \
  PYTHONUNBUFFERED=1 \
  PYTHONPATH="${ROOT}/backend" \
  ARMPI_MODE=hardware \
  ARMPI_GATEWAY_URL="${ARMPI_GATEWAY_URL}" \
  ARMPI_GATEWAY_TOKEN="${ARMPI_GATEWAY_TOKEN}" \
  ARMPI_HARDWARE_MOTION=0 \
  DB_PATH="${DB_PATH}" \
  BIND_HOST=127.0.0.1 \
  PORT="${PORT}" \
  FRONTEND_DIST="${ROOT}/frontend/dist" \
  ARMPI_URDF_PATH="${ROOT}/backend/tests/fixtures/armpi_ultra_test.urdf" \
  ARMPI_VISUAL_MODEL="${ROOT}/configs/visual_model.yaml" \
  "${PYTHON}" -m uvicorn app.main:create_app \
    --factory \
    --app-dir "${ROOT}/backend" \
    --host 127.0.0.1 \
    --port "${PORT}" \
    --log-level warning
