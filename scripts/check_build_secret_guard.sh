#!/usr/bin/env bash
# Prove the frontend build refuses secret-like VITE_* variables and that the
# current dist contains no test sentinel. Test-only sentinels, never real keys.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/frontend"

NODE="$(command -v node)"
clean_env=(env -i PATH="$PATH" HOME="$HOME" LANG="${LANG:-C.UTF-8}")

"${clean_env[@]}" "$NODE" scripts/check-build-env.mjs

for name in VITE_API_TOKEN VITE_GATEWAY_SECRET VITE_SIGNING_KEY; do
  if "${clean_env[@]}" "$name=e2e-sentinel" "$NODE" scripts/check-build-env.mjs >/dev/null 2>&1; then
    echo "ERROR: $name was accepted by the build secret guard" >&2
    exit 1
  fi
done

if [[ ! -d dist ]]; then
  echo "ERROR: frontend/dist is missing; run npm run build before this guard" >&2
  exit 1
fi
if grep -Rq "e2e-sentinel" dist 2>/dev/null; then
  echo "ERROR: a test sentinel leaked into frontend/dist" >&2
  exit 1
fi

echo "Build secret guard OK: secret-like VITE_* values are refused and dist is clean"
