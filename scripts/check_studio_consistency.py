#!/usr/bin/env python3
"""Consistency checks for current JCHENG Studio sources.

This script is deliberately small and deterministic. It checks the current
sources and current docs; historical evidence, archived reports and changelog
entries are not rewritten. Run it from the repository root:

    python3 scripts/check_studio_consistency.py
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FAILURES: list[str] = []

ALLOWED_STATUSES = {
    "FIXED_VERIFIED",
    "ALREADY_FIXED_VERIFIED",
    "NOT_APPLICABLE_WITH_EVIDENCE",
    "BLOCKED_EXTERNAL",
    "PENDING_HARDWARE_ACCEPTANCE",
    "OPEN",
}


def fail(message: str) -> None:
    FAILURES.append(message)


def read(path: Path) -> str:
    if not path.is_file():
        fail(f"missing file: {path.relative_to(ROOT)}")
        return ""
    return path.read_text(encoding="utf-8")


def check_versions() -> None:
    product = read(ROOT / "VERSION").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", product):
        fail(f"VERSION is not semver: {product!r}")
        return
    capability = yaml.safe_load(read(ROOT / "capability.yaml")) or {}
    if str(capability.get("version")) != product:
        fail(
            "capability.yaml version "
            f"{capability.get('version')!r} != VERSION {product!r}"
        )
    pyproject = read(ROOT / "backend" / "pyproject.toml")
    match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    if not match or match.group(1) != product:
        fail(f"backend/pyproject.toml version != VERSION {product!r}")
    init = read(ROOT / "backend" / "app" / "__init__.py")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', init)
    if not match or match.group(1) != product:
        fail(f"backend/app/__init__.py __version__ != VERSION {product!r}")
    package = json.loads(read(ROOT / "frontend" / "package.json") or "{}")
    if str(package.get("version")) != product:
        fail(f"frontend/package.json version != VERSION {product!r}")
    lock = json.loads(read(ROOT / "frontend" / "package-lock.json") or "{}")
    if str(lock.get("version")) != product or str(
        (lock.get("packages") or {}).get("", {}).get("version")
    ) != product:
        fail("frontend/package-lock.json root version != VERSION")


def check_contract() -> None:
    capability = yaml.safe_load(read(ROOT / "capability.yaml")) or {}
    contract = capability.get("contract") or {}
    interfaces = str(contract.get("interfaces", ""))
    if interfaces != ">=0.9,<0.10":
        fail(f"capability.yaml interfaces range is {interfaces!r}, expected '>=0.9,<0.10'")
    source = read(ROOT / "backend" / "app" / "adapters" / "gateway_v1.py")
    match = re.search(r'EXPECTED_CONTRACT_HASH\s*=\s*\(\s*"([^"]+)"', source)
    if not match:
        fail("gateway_v1.py EXPECTED_CONTRACT_HASH not found")
        return
    expected = match.group(1)
    if contract.get("contract_hash") != expected:
        fail(
            "capability.yaml contract_hash does not match gateway_v1.py "
            "EXPECTED_CONTRACT_HASH"
        )
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected):
        fail("EXPECTED_CONTRACT_HASH is not a sha256 hash")


def check_vendored_contract_schema() -> None:
    schema_path = ROOT / "backend" / "app" / "contracts" / "messages.v1.schema.json"
    source = read(ROOT / "backend" / "app" / "contract_schema.py")
    match = re.search(r'SCHEMA_SHA256\s*=\s*"([^"]+)"', source)
    if not match:
        fail("contract_schema.py SCHEMA_SHA256 not found")
        return
    expected = match.group(1)
    if not schema_path.is_file():
        fail("the vendored interfaces v0.9.0 schema is missing")
        return
    digest = "sha256:" + hashlib.sha256(schema_path.read_bytes()).hexdigest()
    if digest != expected:
        fail("the vendored contract schema does not match SCHEMA_SHA256")
    readme = read(schema_path.parent / "README.md")
    for phrase in ("v0.9.0", "0dc7f730", expected):
        if phrase not in readme:
            fail(f"contract schema provenance is missing {phrase!r}")


def check_secrets_and_brand() -> None:
    frontend = ROOT / "frontend" / "src"
    for path in frontend.rglob("*"):
        if not path.is_file() or path.suffix not in {".ts", ".tsx"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if re.search(r"VITE_[A-Z0-9_]*TOKEN", text):
            fail(f"{path.relative_to(ROOT)} uses a VITE_*TOKEN build secret")
        if re.search(r"[?&]token=", text):
            fail(f"{path.relative_to(ROOT)} appends a token to a URL")
    index = read(ROOT / "frontend" / "index.html")
    if "JCHENG Studio" not in index:
        fail("frontend/index.html title does not name JCHENG Studio")
    main = read(ROOT / "backend" / "app" / "main.py")
    if 'title="JCHENG Studio"' not in main:
        fail("backend app title is not JCHENG Studio")
    if 'title="ArmPi Debug Studio"' in main:
        fail("backend app still uses the historical product title as the app title")


def check_current_docs() -> None:
    for name in (
        "docs/TERMINOLOGY.md",
        "docs/operations/STUDIO_RECOVERY.md",
        "docs/audits/STUDIO-HARDENING-20261207.md",
        "docs/audits/studio-hardening-findings.json",
    ):
        if not (ROOT / name).is_file():
            fail(f"missing current document: {name}")
    terminology = read(ROOT / "docs" / "TERMINOLOGY.md")
    for phrase in ("JCHENG Studio", "系统软件停止", "STOP_REQUESTED"):
        if phrase not in terminology:
            fail(f"docs/TERMINOLOGY.md is missing {phrase!r}")
    readme = read(ROOT / "README.md")
    if "JCHENG Studio" not in readme:
        fail("README.md does not name JCHENG Studio")
    if "jcheng-interfaces` v0.8.0" in readme:
        fail("README.md still presents interfaces v0.8.0 as the current pin")
    # Current status headers must name the product version from VERSION.
    product = read(ROOT / "VERSION").strip()
    for doc in (
        "docs/ARCHITECTURE.md",
        "docs/INTEGRATION.md",
        "ROADMAP.md",
        "ACCEPTANCE.md",
    ):
        head = "\n".join(read(ROOT / doc).splitlines()[:12])
        if product not in head:
            fail(f"{doc} status header does not name the current VERSION {product}")
    catalog = read(ROOT / "configs" / "devices" / "catalog.yaml")
    if re.search(r"^\s+- id: teach\s*$", catalog, re.MULTILINE):
        fail("configs/devices/catalog.yaml still advertises the retired teach surface")


def check_findings_ledger() -> None:
    path = ROOT / "docs" / "audits" / "studio-hardening-findings.json"
    if not path.is_file():
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(f"findings ledger is not valid JSON: {exc}")
        return
    findings = payload.get("findings")
    if not isinstance(findings, list) or not findings:
        fail("findings ledger has no findings")
        return
    seen: set[str] = set()
    for item in findings:
        identifier = str(item.get("id", ""))
        if not identifier:
            fail("findings ledger entry without id")
        if identifier in seen:
            fail(f"duplicate finding id: {identifier}")
        seen.add(identifier)
        if item.get("status") not in ALLOWED_STATUSES:
            fail(f"{identifier}: invalid status {item.get('status')!r}")
        for key in (
            "severity",
            "evidence_status",
            "affected_paths",
            "preconditions",
            "reproduction",
            "root_cause",
            "fix_summary",
            "tests",
            "test_run",
            "commit",
            "external_dependency",
            "remaining_risk",
        ):
            if key not in item:
                fail(f"{identifier}: missing ledger field {key}")


def check_release_artifacts() -> None:
    script = ROOT / "tools" / "studio" / "release_artifacts.py"
    result = subprocess.run(
        [sys.executable, str(script), "check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        fail(
            "release artifacts check failed: "
            + (result.stderr or result.stdout).strip().replace("\n", "; ")
        )


def main() -> int:
    check_versions()
    check_contract()
    check_vendored_contract_schema()
    check_secrets_and_brand()
    check_current_docs()
    check_findings_ledger()
    check_release_artifacts()
    if FAILURES:
        print("CONSISTENCY CHECK FAILED", file=sys.stderr)
        for item in FAILURES:
            print(f"- {item}", file=sys.stderr)
        return 1
    print(
        "Consistency check OK: versions, contract, brand, secrets, docs, ledger, "
        "release artifacts"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
