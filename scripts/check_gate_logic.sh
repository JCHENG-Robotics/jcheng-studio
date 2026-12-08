#!/usr/bin/env bash
# Exercise the final studio-gate aggregation logic with synthetic job results.
# Mirrors .github/workflows/ci.yml: only "success" for every necessary job may
# pass; failure, cancelled, skipped and a missing result all fail.
set -euo pipefail

evaluate() {
  local failed=0
  for result in "$@"; do
    if [[ "$result" != "success" ]]; then
      failed=1
    fi
  done
  return "$failed"
}

expect_pass() {
  if ! evaluate "$@"; then
    echo "ERROR: expected pass for: $*" >&2
    exit 1
  fi
}

expect_fail() {
  if evaluate "$@"; then
    echo "ERROR: expected fail for: $*" >&2
    exit 1
  fi
}

expect_pass success success success success success success
expect_fail success success failure success success success
expect_fail success success cancelled success success success
expect_fail success success skipped success success success
expect_fail success success "" success success success
expect_fail failure cancelled skipped "" success success

echo "Gate logic OK: only six successful necessary jobs pass"
