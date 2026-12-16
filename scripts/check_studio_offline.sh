#!/usr/bin/env bash
# Offline verification entry for jcheng-studio.
#
#   bash scripts/check_studio_offline.sh
#
# Local offline verification entry. It refuses to run when the environment
# looks like a hardware session, then runs the same checks CI runs as separate
# jobs (keep the step list and .github/workflows/ci.yml in sync):
#
#   1. hardware-environment guard (not counted as a step)
#   2. repository gate (documents, secrets, links, root tests)
#   3. backend tests
#   4. gate-logic check (studio-gate aggregation)
#   5. frontend unit tests
#   6. frontend production build
#   7. build-secret guard (secret-like VITE_* refused, dist clean)
#   8. consistency checks (contract, terminology, build identity)
#   9. mock browser E2E (no device, no DDS, no real gateway)
#
# Every step is logged under $STUDIO_TEST_ROOT/logs. A failing step stops the
# run and is reported with its exit code; no step is skipped silently.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# ---------------------------------------------------------------- isolation
# Refuse to run with any real device/robot coordinates in the environment.
# Values inherited from an operator shell must never reach the mock suite.
refuse_env() {
  local name="$1"
  local value="${!name:-}"
  if [[ -n "$value" && "$value" != "0" && "$value" != "false" ]]; then
    echo "ERROR: $name is set; the offline entry never runs against real hardware." >&2
    echo "       Unset it (and any SSH tunnel) before running this script." >&2
    exit 2
  fi
}
refuse_env ARMPI_E2E_HARDWARE
for name in \
  ARMPI_GATEWAY_URL \
  ARMPI_GATEWAY_TOKEN \
  ARMPI_CAMERA_GATEWAY_URL \
  ARMPI_CAMERA_GATEWAY_TOKEN \
  ARMPI_GATEWAY_V1_URL \
  ARMPI_GATEWAY_V1_TOKEN \
  ARMPI_SYSTEM_STOP \
  ARMPI_SYSTEM_INTENT \
  ARMPI_PIPER_REPLAY \
  JCHENG_CAPTURE_URL \
  JCHENG_CAPTURE_TOKEN \
  JCHENG_TELEOP_STATUS_URL \
  E2E_HARDWARE_PORT \
  ARMPI_HARDWARE_MOTION
do
  # Same rule as refuse_env: explicit 0/false values are harmless and allowed.
  refuse_env "$name"
done

# Dedicated temporary root for DBs, trajectories, browser reports and logs.
if [[ -z "${STUDIO_TEST_ROOT:-}" ]]; then
  STUDIO_TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/studio-offline.XXXXXX")"
  OWN_TEST_ROOT=1
else
  mkdir -p "$STUDIO_TEST_ROOT"
  OWN_TEST_ROOT=0
fi
export STUDIO_TEST_ROOT
LOG_DIR="$STUDIO_TEST_ROOT/logs"
mkdir -p "$LOG_DIR"
echo "offline test root: $STUDIO_TEST_ROOT"

# ------------------------------------------------------------ interpreter
# Resolve an interpreter explicitly; never assume a machine-local .venv path.
PYTHON="${STUDIO_PYTHON:-}"
if [[ -z "$PYTHON" ]]; then
  if [[ -x "$ROOT/backend/.venv/bin/python" ]]; then
    PYTHON="$ROOT/backend/.venv/bin/python"
  else
    PYTHON="$(command -v python3)"
  fi
fi
if ! "$PYTHON" - <<'PY'
import sys
try:
    import fastapi, httpx, pytest, yaml  # noqa: F401
except Exception as exc:  # pragma: no cover - environment check
    print(f"missing dependency: {exc}", file=sys.stderr)
    raise SystemExit(1)
PY
then
  echo "ERROR: $PYTHON cannot import fastapi/httpx/pytest/PyYAML." >&2
  echo "       Install backend dev dependencies or set STUDIO_PYTHON." >&2
  exit 2
fi
APP_FILE="$(PYTHONPATH="$ROOT/backend" "$PYTHON" -c 'import app; print(app.__file__)')"
case "$APP_FILE" in
  "$ROOT/backend/"*) ;;
  *)
    echo "ERROR: the interpreter resolves app from $APP_FILE, not $ROOT/backend." >&2
    exit 2
    ;;
esac
export STUDIO_PYTHON="$PYTHON"

if [[ ! -d "$ROOT/frontend/node_modules" ]]; then
  echo "ERROR: frontend/node_modules is missing; run 'npm ci' in frontend/." >&2
  exit 2
fi

step=0
run_step() {
  local name="$1"
  shift
  step=$((step + 1))
  local log="$LOG_DIR/$(printf '%02d' "$step")-${name}.log"
  echo
  echo "== [$step] $name"
  set +e
  "$@" 2>&1 | tee "$log"
  local code=${PIPESTATUS[0]}
  set -e
  echo "-- [$step] $name exit=$code log=$log"
  if [[ "$code" -ne 0 ]]; then
    echo "OFFLINE VERIFICATION FAILED at step $step ($name), exit $code" >&2
    exit "$code"
  fi
}

run_step repo-gate bash scripts/check_repo_gate.sh
run_step backend-tests bash -c "cd '$ROOT/backend' && '$PYTHON' -m pytest tests -o addopts='' -q"
run_step gate-logic bash scripts/check_gate_logic.sh
run_step frontend-tests bash -c "cd '$ROOT/frontend' && npm test"
run_step frontend-build bash -c "cd '$ROOT/frontend' && npm run build"
run_step build-secret-guard bash scripts/check_build_secret_guard.sh
run_step consistency "$PYTHON" scripts/check_studio_consistency.py

# A free loopback port; never reuse a server or a robot tunnel.
E2E_PORT="$("$PYTHON" - <<'PY'
import socket
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
    sock.bind(("127.0.0.1", 0))
    print(sock.getsockname()[1])
PY
)"
export E2E_PORT
echo "mock E2E port: $E2E_PORT"
run_step mock-e2e bash -c "cd '$ROOT/frontend' && npx playwright test"

echo
echo "OFFLINE VERIFICATION OK: $step steps, logs in $LOG_DIR"
if [[ "${OWN_TEST_ROOT:-0}" == "1" ]]; then
  echo "temporary root retained for evidence: $STUDIO_TEST_ROOT"
fi
