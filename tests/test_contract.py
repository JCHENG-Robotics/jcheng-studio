"""Contract checks for the jcheng-studio capability manifest.

The checks mirror `capability-manifest.v1.schema.json` in jcheng-interfaces
without adding a jsonschema runtime dependency. They also pin the document set
and the README structure required by the organization documentation standard.
"""

from pathlib import Path
import json
import re

import yaml

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = yaml.safe_load((ROOT / "capability.yaml").read_text(encoding="utf-8"))

TOP_LEVEL = {
    "schema_version",
    "name",
    "version",
    "contract",
    "safety",
    "hardware_access",
    "runtime",
}
CONTRACT_HASH = (
    "sha256:e2688e9370382127d5886f3d50bfae37caed244a1eb8ce24cf27e94be44cd74f"
)


def test_top_level_fields():
    assert set(MANIFEST) == TOP_LEVEL


def test_identity_and_version():
    assert MANIFEST["schema_version"] == 1
    assert MANIFEST["name"] == "jcheng-studio"
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", MANIFEST["version"])
    assert MANIFEST["version"] == (ROOT / "VERSION").read_text().strip()


def test_contract_hash_and_ranges():
    contract = MANIFEST["contract"]
    assert set(contract) == {"interfaces", "contract_hash", "system_api"}
    assert contract["interfaces"] == ">=0.9,<0.10"
    assert contract["system_api"] == ">=0.1,<0.2"
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", contract["contract_hash"])
    assert contract["contract_hash"] == CONTRACT_HASH


def test_safety_is_observer_with_intent_scopes():
    safety = MANIFEST["safety"]
    assert set(safety) == {
        "class",
        "scopes",
        "requires_lease",
        "max_rate_hz",
        "deadman_ms",
    }
    # The Studio forwards arm/gripper intent; the system layer owns the lease.
    assert safety["class"] == "observer"
    assert safety["scopes"] == ["arm", "gripper"]
    # Required by the v1 schema; the Studio never becomes a lease holder.
    assert safety["requires_lease"] is True
    assert safety["max_rate_hz"] == 1
    assert safety["deadman_ms"] == 500


def test_hardware_access_is_none():
    assert MANIFEST["hardware_access"] == "none"


def test_runtime_surface_is_empty():
    runtime = MANIFEST["runtime"]
    assert set(runtime) == {"ros_domains", "publishes", "subscribes"}
    assert runtime["ros_domains"] == []
    assert runtime["publishes"] == []
    assert runtime["subscribes"] == []


def test_document_set_exists():
    for name in (
        "README.md",
        "README.zh-CN.md",
        "ROADMAP.md",
        "CHANGELOG.md",
        "ACCEPTANCE.md",
        "LICENSE-REVIEW.md",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "release/1.0.0/sbom.cdx.json",
        "release/1.0.0/lock-snapshot.yaml",
        "release/1.0.0/SHA256SUMS",
        "release/1.0.0/acceptance-report.json",
        "docs/ARCHITECTURE.md",
        "docs/INTEGRATION.md",
        "docs/SESSIONS.md",
        "docs/MIGRATION.md",
        "docs/PRD.md",
        "docs/GATEWAY_V1.md",
        "docs/LAN_WORKBENCH.md",
        "docs/CAPTURE.md",
        "docs/DEVICE_WORKSPACES.md",
        "docs/PIPER_REPLAY.md",
        "docs/CONFIGURATION.md",
        "docs/TERMINOLOGY.md",
        "docs/legacy/README.md",
        "backend/pyproject.toml",
        "backend/tests/fixtures/armpi_ultra_test.urdf",
        "packages/jcheng_core/pyproject.toml",
        "frontend/package.json",
        "configs/calibration/calibration_table_down_20261118.json",
        "scripts/check_repo_gate.sh",
        "evidence/20261126_scaffold/README.md",
        "evidence/20261126_console_port/README.md",
        "evidence/20261126_gateway_v1/README.md",
        "evidence/20261126_gateway_ws/README.md",
        "evidence/20261126_sessions/README.md",
        "evidence/20261126_intent/README.md",
        "evidence/20261126_replay/README.md",
    ):
        assert (ROOT / name).is_file(), f"missing {name}"


def test_readme_required_sections():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for heading in (
        "## Scope and boundary",
        "## Repository layout",
        "## Requirements",
        "## Quick start",
        "## Validation status",
        "## Related repositories",
        "## License",
    ):
        assert heading in text, f"missing section {heading}"


def test_status_vocabulary():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    match = re.search(r"Status: \*\*([^*]+)\*\*", readme)
    assert match, "README status block not found"
    assert match.group(1) in {"Experimental", "Deployed", "Frozen", "Archived"}

    # No ad-hoc status synonyms in the root documents.
    for name in ("README.md", "ROADMAP.md", "ACCEPTANCE.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert not re.search(r"\b(Done|Finished|WIP|TODO|TBD)\b", text), name


def test_license_approved_with_notices():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert license_text.startswith("MIT License\n")
    assert "Copyright (c) 2026 Kewei (Jericho) Cheng" in license_text
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "excluded from the MIT license" in notices
    assert "armpi-ultra.jpg" in notices and "piper-x.jpg" in notices
    review = (ROOT / "LICENSE-REVIEW.md").read_text(encoding="utf-8")
    assert "Status: **approved**" in review


def test_release_artifacts_verify():
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "studio" / "release_artifacts.py"), "check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = (ROOT / "release" / "1.0.0" / "acceptance-report.json")
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["operator"] == "JerichoCheng"
    assert payload["reviewer"] == "JerichoSwaine"
    assert payload["result"] == "pass"
    assert payload["lockfile"] == "release/1.0.0/lock-snapshot.yaml"
