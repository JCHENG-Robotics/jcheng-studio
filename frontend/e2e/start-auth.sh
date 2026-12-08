#!/usr/bin/env bash
# Start a token-protected mock backend for the offline auth E2E spec.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PORT="${E2E_AUTH_PORT:-18768}"

if [[ "${ARMPI_E2E_HARDWARE:-}" == "1" ]]; then
  echo "ERROR: ARMPI_E2E_HARDWARE=1 must not reach the offline auth launcher." >&2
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

TEST_ROOT="${STUDIO_TEST_ROOT:-${TMPDIR:-/tmp}}"
RUN_DIR="${TEST_ROOT}/e2e-auth-${PORT}"
case "$RUN_DIR" in
  "${TEST_ROOT}"/*) rm -rf "$RUN_DIR" ;;
  *)
    echo "ERROR: refusing to clean a path outside STUDIO_TEST_ROOT: $RUN_DIR" >&2
    exit 2
    ;;
esac
mkdir -p "$RUN_DIR"

# A test-only sentinel, never a real operator token.
AUTH_TOKEN="${E2E_AUTH_TOKEN:-e2e-sentinel-token}"

exec env -i \
  PATH="${PATH}" \
  HOME="${HOME}" \
  LANG="${LANG:-C.UTF-8}" \
  TMPDIR="${TMPDIR:-/tmp}" \
  PYTHONUNBUFFERED=1 \
  PYTHONPATH="${ROOT}/backend" \
  ARMPI_MODE=mock \
  ARMPI_BACKEND_TOKEN="${AUTH_TOKEN}" \
  DB_PATH="${RUN_DIR}/studio.db" \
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
