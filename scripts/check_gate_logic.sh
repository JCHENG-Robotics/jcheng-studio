#!/usr/bin/env bash
# Exercise the final studio-gate aggregation logic with synthetic job results.
# Mirrors .github/workflows/ci.yml: only "success" for every necessary job may
# pass; failure, cancelled, skipped and a missing result all fail. Also checks
# that ci.yml still defines every job listed in studio-gate.needs.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 - "$ROOT/.github/workflows/ci.yml" <<'PY'
import re
import sys
text = open(sys.argv[1], encoding="utf-8").read()
jobs_block = text.split("\njobs:\n", 1)
if len(jobs_block) != 2:
    raise SystemExit("ci.yml has no jobs block")
jobs_section = jobs_block[1]
job_names = set(re.findall(r"^  ([A-Za-z0-9_-]+):$", jobs_section, re.M))
gate = re.search(r"^  studio-gate:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)", jobs_section, re.M | re.S)
if gate is None:
    raise SystemExit("ci.yml has no studio-gate job")
needs = re.findall(r"^      - ([A-Za-z0-9_-]+)$", gate.group(1), re.M)
if len(needs) != 6 or len(set(needs)) != 6:
    raise SystemExit(f"studio-gate.needs must list six unique jobs, got {needs!r}")
missing = [name for name in needs if name not in job_names]
if missing:
    raise SystemExit(f"studio-gate.needs references undefined jobs: {missing!r}")
print("ci.yml OK: studio-gate needs six defined jobs")
PY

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
