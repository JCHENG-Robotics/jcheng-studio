#!/usr/bin/env python3
"""Generate and verify the jcheng-studio release SBOM and lock snapshot.

The release artifacts are deterministic files under ``release/<VERSION>/``:

- ``sbom.cdx.json``       CycloneDX 1.5 JSON inventory of the application
                          components (backend exact pins, scanner pins, local
                          jcheng-core and the npm lockfile packages).
- ``lock-snapshot.yaml``  Release inputs: version, contract pin, dependency
                          lock hashes, config hashes and the SBOM digest.
- ``SHA256SUMS``          SHA-256 checksums of the two files above.

No network access, robot, device, DDS domain or backend environment is
needed. Licenses for Python packages are an explicit review map: adding a new
dependency without updating it fails generation. The map was verified against
installed package metadata on 2026-12-17 and is listed in LICENSE-REVIEW.md.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONTRACT_VERSION = "0.9.0"
CONTRACT_COMMIT = "0dc7f730924fd0a92d8033868240e20337dced95"
REFERENCE_PROFILE_HASH = (
    "sha256:58d81c1ca03bd9e3996c830daa3fc2f06811cb66111cd2906129960539e688b0"
)
VENDORED_SCHEMA = "backend/app/contracts/messages.v1.schema.json"

# PEP 503-normalized package name -> SPDX license id or SPDX expression.
# Verified against backend/.venv importlib.metadata and /usr/bin/python3
# importlib.metadata on 2026-12-17.
PYTHON_LICENSES = {
    "annotated-doc": "MIT",
    "annotated-types": "MIT",
    "anyio": "MIT",
    "attrs": "MIT",
    "certifi": "MPL-2.0",
    "click": "BSD-3-Clause",
    "fastapi": "MIT",
    "h11": "MIT",
    "httpcore": "BSD-3-Clause",
    "httptools": "MIT",
    "httpx": "BSD-3-Clause",
    "idna": "BSD-3-Clause",
    "iniconfig": "MIT",
    "jsonschema": "MIT",
    "jsonschema-specifications": "MIT",
    "numpy": "BSD-3-Clause",
    "opentelemetry-api": "Apache-2.0",
    "packaging": "Apache-2.0 OR BSD-2-Clause",
    "pluggy": "MIT",
    "pydantic": "MIT",
    "pydantic-core": "MIT",
    "pygments": "BSD-2-Clause",
    "pytest": "MIT",
    "python-dotenv": "BSD-3-Clause",
    "pyyaml": "MIT",
    "referencing": "MIT",
    "rpds-py": "MIT",
    "starlette": "BSD-3-Clause",
    "typing-extensions": "PSF-2.0",
    "typing-inspection": "MIT",
    "uvicorn": "BSD-3-Clause",
    "uvloop": "MIT",
    "watchfiles": "MIT",
    "websockets": "BSD-3-Clause",
}
SCANNER_LICENSES = {
    "numpy": "BSD-3-Clause",
    "pyarrow": "Apache-2.0",
    "pillow": "MIT-CMU",
}


class ArtifactError(RuntimeError):
    pass


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def read_version() -> str:
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ArtifactError(f"VERSION is not numeric semver: {version!r}")
    return version


def read_capability() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "capability.yaml").read_text(encoding="utf-8")) or {}


def parse_pins(path: Path) -> list[tuple[str, str]]:
    pins: list[tuple[str, str]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^\s;#]+)", line)
        if not match:
            raise ArtifactError(f"{path.relative_to(ROOT)}: unsupported pin line {line!r}")
        pins.append((match.group(1), match.group(2)))
    return pins


def parse_pyproject_version(path: Path) -> str:
    match = re.search(
        r'^version\s*=\s*"([^"]+)"',
        path.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    if not match:
        raise ArtifactError(f"{path.relative_to(ROOT)}: no version field")
    return match.group(1)


def license_entries(value: str | None, *, fallback_name: str = "") -> list[dict[str, Any]]:
    """Translate an SPDX id/expression or a free-form license into CycloneDX."""
    if not value:
        return []
    text = str(value).strip()
    if not text:
        return []
    if any(token in text for token in (" OR ", " AND ", " WITH ")):
        return [{"expression": text}]
    if re.fullmatch(r"[A-Za-z0-9.+-]+", text):
        return [{"license": {"id": text}}]
    return [{"license": {"name": fallback_name or text}}]


def project_license() -> str | None:
    """Only declare a project license once the approved LICENSE file exists."""
    path = ROOT / "LICENSE"
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    if text.lstrip().startswith("MIT License"):
        return "MIT"
    return None


def collect_components() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build the sorted component list and a summary of the input groups."""
    backend_constraints = ROOT / "backend" / "constraints.txt"
    scanner_requirements = (
        ROOT / "backend" / "app" / "review_intake" / "scanner-requirements.txt"
    )
    package_lock = ROOT / "frontend" / "package-lock.json"
    core_pyproject = ROOT / "packages" / "jcheng_core" / "pyproject.toml"

    python_components: dict[tuple[str, str], dict[str, Any]] = {}

    def add_python(name: str, version: str, source: str) -> None:
        normalized = normalize_name(name)
        license_map = (
            PYTHON_LICENSES if source == "backend-constraints" else SCANNER_LICENSES
        )
        if normalized not in license_map:
            raise ArtifactError(
                f"no reviewed license for Python dependency {name!r} ({source}); "
                "update LICENSE-REVIEW.md and PYTHON_LICENSES/SCANNER_LICENSES"
            )
        key = (normalized, version)
        existing = python_components.get(key)
        if existing is not None:
            if source not in existing["sources"]:
                existing["sources"].append(source)
            return
        python_components[key] = {
            "type": "library",
            "bom-ref": f"pkg:pypi/{normalized}@{version}",
            "name": name,
            "version": version,
            "purl": f"pkg:pypi/{normalized}@{version}",
            "licenses": license_entries(license_map[normalized], fallback_name=name),
            "properties": [{"name": "jcheng:source", "value": source}],
            "sources": [source],
        }

    for name, version in parse_pins(backend_constraints):
        add_python(name, version, "backend-constraints")
    for name, version in parse_pins(scanner_requirements):
        add_python(name, version, "scanner-requirements")

    core_version = parse_pyproject_version(core_pyproject)
    core = {
        "type": "library",
        "bom-ref": f"pkg:generic/jcheng-core@{core_version}",
        "name": "jcheng-core",
        "version": core_version,
        "purl": f"pkg:generic/jcheng-core@{core_version}",
        "properties": [
            {"name": "jcheng:source", "value": "packages/jcheng_core"},
        ],
    }
    core_license = project_license()
    if core_license:
        core["licenses"] = license_entries(core_license)
    else:
        core["properties"].append(
            {"name": "jcheng:license-status", "value": "pending-review"}
        )

    npm_components: dict[tuple[str, str], dict[str, Any]] = {}
    lock = json.loads(package_lock.read_text(encoding="utf-8"))
    packages = lock.get("packages") or {}
    for path, entry in packages.items():
        if not path or not isinstance(entry, dict):
            continue
        if entry.get("link"):
            continue
        version = entry.get("version")
        if not version:
            continue
        if path.startswith("node_modules/"):
            name = path[len("node_modules/") :]
        elif "/node_modules/" in path:
            name = path.rsplit("/node_modules/", 1)[1]
        else:
            continue
        name = str(entry.get("name") or name)
        dev = bool(entry.get("dev", False))
        key = (name, str(version))
        existing = npm_components.get(key)
        if existing is not None:
            existing["_dev"] = existing["_dev"] and dev
            continue
        npm_components[key] = {
            "type": "library",
            "bom-ref": f"pkg:npm/{name}@{version}",
            "name": name,
            "version": str(version),
            "purl": f"pkg:npm/{name}@{version}",
            "licenses": license_entries(entry.get("license"), fallback_name=name),
            "properties": [
                {
                    "name": "jcheng:dependency-group",
                    "value": "dev" if dev else "runtime",
                },
                {"name": "jcheng:source", "value": "frontend-package-lock"},
            ],
            "_dev": dev,
        }
    for component in npm_components.values():
        component.pop("_dev", None)

    for component in python_components.values():
        sources = component.pop("sources")
        component["properties"] = [
            {"name": "jcheng:source", "value": ",".join(sorted(sources))}
        ]

    components = sorted(
        [
            *python_components.values(),
            *npm_components.values(),
            core,
        ],
        key=lambda item: (item["name"].lower(), item["version"], item["purl"]),
    )

    summary = {
        "backend_packages": len(parse_pins(backend_constraints)),
        "scanner_packages": len(parse_pins(scanner_requirements)),
        "scanner_distinct": len(
            {normalize_name(name) for name, _ in parse_pins(scanner_requirements)}
            - {normalize_name(name) for name, _ in parse_pins(backend_constraints)}
        ),
        "frontend_packages": len(npm_components),
        "local_packages": 1,
        "total": len(components),
    }
    return components, summary


def build_sbom(version: str, timestamp: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    components, summary = collect_components()
    project = {
        "type": "application",
        "bom-ref": f"pkg:generic/jcheng-studio@{version}",
        "name": "jcheng-studio",
        "version": version,
        "purl": f"pkg:generic/jcheng-studio@{version}",
        "properties": [
            {"name": "jcheng:contract-interfaces", "value": ">=0.9,<0.10"},
            {"name": "jcheng:contract-version", "value": CONTRACT_VERSION},
            {"name": "jcheng:contract-hash", "value": read_capability()["contract"]["contract_hash"]},
            {"name": "jcheng:license-status", "value": "approved" if project_license() else "pending-review"},
            {
                "name": "jcheng:hardware-access",
                "value": read_capability().get("hardware_access", "none"),
            },
        ],
    }
    license_id = project_license()
    if license_id:
        project["licenses"] = license_entries(license_id)
    metadata: dict[str, Any] = {
        "tools": {
            "components": [
                {
                    "type": "application",
                    "name": "jcheng-studio-release-artifacts",
                    "version": version,
                }
            ]
        },
        "component": project,
    }
    if timestamp:
        metadata["timestamp"] = timestamp
    serial = uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"https://github.com/JCHENG-Robotics/jcheng-studio/sbom/{version}",
    )
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{serial}",
        "version": 1,
        "metadata": metadata,
        "components": components,
    }
    return sbom, summary


def write_sbom(path: Path, sbom: dict[str, Any]) -> bytes:
    data = (json.dumps(sbom, indent=2, ensure_ascii=False, sort_keys=False) + "\n").encode(
        "utf-8"
    )
    path.write_bytes(data)
    return data


def build_lock_snapshot(
    *,
    version: str,
    channel: str,
    timestamp: str,
    sbom_digest: str,
    sbom_summary: dict[str, Any],
    commit: str | None,
) -> dict[str, Any]:
    capability = read_capability()
    contract = capability.get("contract") or {}
    files = {
        "capability": "capability.yaml",
        "backend_pyproject": "backend/pyproject.toml",
        "backend_constraints": "backend/constraints.txt",
        "scanner_requirements": "backend/app/review_intake/scanner-requirements.txt",
        "vendored_contract_schema": VENDORED_SCHEMA,
        "frontend_package_json": "frontend/package.json",
        "frontend_package_lock": "frontend/package-lock.json",
        "device_catalog": "configs/devices/catalog.yaml",
        "consoles": "configs/consoles.yaml",
    }
    hashes = {
        key: {"path": rel, "sha256": sha256_file(ROOT / rel)}
        for key, rel in files.items()
    }
    lock = {
        "schema_version": 1,
        "release": version,
        "version": version,
        "channel": channel,
        "created_at": timestamp,
        "source": {
            "repository": "https://github.com/JCHENG-Robotics/jcheng-studio",
            "tag": f"v{version}",
            "commit": commit,
            "commit_note": (
                "Resolved from the release tag; a committed snapshot cannot contain "
                "the hash of the commit that contains it."
            ),
        },
        "contract": {
            "interfaces": contract.get("interfaces"),
            "version": CONTRACT_VERSION,
            "interface_commit": CONTRACT_COMMIT,
            "contract_hash": contract.get("contract_hash"),
            "system_api": contract.get("system_api"),
            "vendored_schema": copy.deepcopy(hashes["vendored_contract_schema"]),
        },
        "toolchain": {
            "python": "3.12",
            "node": "20",
            "npm_lockfile_version": 3,
            "os": "ubuntu-latest",
        },
        "dependency_locks": {
            "capability": hashes["capability"],
            "backend_pyproject": hashes["backend_pyproject"],
            "backend_constraints": {
                **hashes["backend_constraints"],
                "components": sbom_summary["backend_packages"],
            },
            "scanner_requirements": {
                **hashes["scanner_requirements"],
                "components": sbom_summary["scanner_packages"],
            },
            "vendored_contract_schema": copy.deepcopy(hashes["vendored_contract_schema"]),
            "frontend_package_json": hashes["frontend_package_json"],
            "frontend_package_lock": {
                **hashes["frontend_package_lock"],
                "components": sbom_summary["frontend_packages"],
            },
            "configs": {
                "device_catalog": hashes["device_catalog"],
                "consoles": hashes["consoles"],
            },
            "local_packages": {"jcheng-core": "0.1.0"},
        },
        "robot": {
            "profile_owner": "jcheng-system",
            "reference_device": "agilex.piper-x",
            "reference_profile_hash": REFERENCE_PROFILE_HASH,
            "device_catalog": copy.deepcopy(hashes["device_catalog"]),
            "note": (
                "Studio is an HTTP/WS L4 console and owns no robot profile; "
                "the runtime profile_hash is reported by the system gateway. "
                "The reference hash is the supervised 2026-12-16 PiPER X session."
            ),
        },
        "sbom": {
            "path": "sbom.cdx.json",
            "format": "CycloneDX",
            "spec_version": "1.5",
            "sha256": sbom_digest,
            "components": sbom_summary["total"],
        },
        "verification": {
            "ci": ".github/workflows/ci.yml (studio-ci, six required jobs)",
            "offline_entry": "bash scripts/check_studio_offline.sh",
            "hardware_evidence": (
                "evidence/20261216_piper_replay_v013_hardware_acceptance/README.md"
            ),
            "accessibility_audit": (
                "docs/audits/ACCESSIBILITY-AUDIT-20261217.md"
            ),
        },
    }
    return lock


def write_lock_snapshot(path: Path, lock: dict[str, Any]) -> bytes:
    data = yaml.safe_dump(
        lock, sort_keys=False, allow_unicode=True, width=100
    ).encode("utf-8")
    path.write_bytes(data)
    return data


def write_checksums(path: Path, files: dict[str, bytes]) -> bytes:
    lines = [
        f"{sha256_bytes(data).split(':', 1)[1]}  {name}"
        for name, data in sorted(files.items())
    ]
    data = ("\n".join(lines) + "\n").encode("utf-8")
    path.write_bytes(data)
    return data


def release_dir(version: str) -> Path:
    return ROOT / "release" / version


def generate(args: argparse.Namespace) -> int:
    version = read_version()
    timestamp = args.timestamp or datetime.now(timezone.utc).replace(
        microsecond=0
    ).isoformat().replace("+00:00", "Z")
    try:
        datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ArtifactError(f"invalid --timestamp {timestamp!r}: {exc}") from exc
    if args.commit is not None and not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        raise ArtifactError("--commit must be a 40-character lowercase hex SHA")
    directory = Path(args.out_dir) if args.out_dir else release_dir(version)
    directory.mkdir(parents=True, exist_ok=True)

    sbom, summary = build_sbom(version, timestamp)
    sbom_bytes = write_sbom(directory / "sbom.cdx.json", sbom)
    sbom_digest = sha256_bytes(sbom_bytes)

    lock = build_lock_snapshot(
        version=version,
        channel=args.channel,
        timestamp=timestamp,
        sbom_digest=sbom_digest,
        sbom_summary=summary,
        commit=args.commit,
    )
    lock_bytes = write_lock_snapshot(directory / "lock-snapshot.yaml", lock)
    checksum_bytes = write_checksums(
        directory / "SHA256SUMS",
        {"sbom.cdx.json": sbom_bytes, "lock-snapshot.yaml": lock_bytes},
    )
    print(
        f"wrote {directory.relative_to(ROOT) if directory.is_relative_to(ROOT) else directory}: "
        f"{summary['total']} components "
        f"({summary['backend_packages']} backend, {summary['scanner_packages']} scanner, "
        f"{summary['frontend_packages']} npm, 1 local); "
        f"sbom {sbom_digest}; checksums {sha256_bytes(checksum_bytes).split(':', 1)[1][:12]}"
    )
    return 0


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def check() -> int:
    errors: list[str] = []
    version = read_version()
    directory = release_dir(version)
    for name in (
        "sbom.cdx.json",
        "lock-snapshot.yaml",
        "SHA256SUMS",
        "acceptance-report.json",
    ):
        if not (directory / name).is_file():
            fail(errors, f"missing release/{version}/{name}")
    if errors:
        for item in errors:
            print(f"ERROR: {item}", file=sys.stderr)
        return 1

    sbom_path = directory / "sbom.cdx.json"
    lock_path = directory / "lock-snapshot.yaml"
    sums_path = directory / "SHA256SUMS"

    try:
        sbom = json.loads(sbom_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(errors, f"sbom.cdx.json is not valid JSON: {exc}")
        sbom = {}
    try:
        lock = yaml.safe_load(lock_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        fail(errors, f"lock-snapshot.yaml is not valid YAML: {exc}")
        lock = {}

    if sbom.get("bomFormat") != "CycloneDX" or sbom.get("specVersion") != "1.5":
        fail(errors, "SBOM format/specVersion must be CycloneDX 1.5")
    metadata = sbom.get("metadata") or {}
    project = metadata.get("component") or {}
    if project.get("name") != "jcheng-studio" or project.get("version") != version:
        fail(errors, "SBOM metadata.component does not match jcheng-studio/VERSION")
    expected_license = project_license()
    if expected_license:
        licenses = json.dumps(project.get("licenses") or [])
        if expected_license not in licenses:
            fail(errors, f"SBOM project component does not declare approved license {expected_license}")

    expected_components, summary = collect_components()
    actual_components = sbom.get("components") or []
    expected_keys = {
        (item["name"], item["version"], item["purl"]) for item in expected_components
    }
    actual_keys = {
        (item.get("name"), item.get("version"), item.get("purl"))
        for item in actual_components
        if isinstance(item, dict)
    }
    if expected_keys != actual_keys:
        missing = sorted(expected_keys - actual_keys)[:5]
        extra = sorted(actual_keys - expected_keys)[:5]
        fail(
            errors,
            f"SBOM components out of date (missing={missing}, extra={extra}); "
            "regenerate release artifacts",
        )
    for item in actual_components:
        if not item.get("licenses"):
            fail(errors, f"SBOM component {item.get('purl')!r} has no license")
    if len(actual_components) != summary["total"]:
        fail(errors, "SBOM component count does not match lock inputs")

    if lock.get("schema_version") != 1:
        fail(errors, "lock snapshot schema_version must be 1")
    if str(lock.get("version")) != version or str(lock.get("release")) != version:
        fail(errors, "lock snapshot version/release must match VERSION")
    if lock.get("channel") not in {"dev", "rc", "stable"}:
        fail(errors, "lock snapshot channel must be dev, rc or stable")
    created_at = str(lock.get("created_at") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", created_at):
        fail(errors, f"lock snapshot created_at is not UTC ISO-8601: {created_at!r}")
    source = lock.get("source") or {}
    if source.get("tag") != f"v{version}":
        fail(errors, f"lock snapshot source.tag must be v{version}")
    commit = source.get("commit")
    if commit is not None and not re.fullmatch(r"[0-9a-f]{40}", str(commit)):
        fail(errors, "lock snapshot source.commit must be null or a 40-hex SHA")

    capability = read_capability()
    if (lock.get("contract") or {}).get("contract_hash") != (
        capability.get("contract") or {}
    ).get("contract_hash"):
        fail(errors, "lock snapshot contract_hash differs from capability.yaml")
    if (lock.get("contract") or {}).get("interfaces") != ">=0.9,<0.10":
        fail(errors, "lock snapshot contract range is not >=0.9,<0.10")

    dependency_locks = lock.get("dependency_locks") or {}
    expected_paths = {
        "capability": "capability.yaml",
        "backend_pyproject": "backend/pyproject.toml",
        "backend_constraints": "backend/constraints.txt",
        "scanner_requirements": "backend/app/review_intake/scanner-requirements.txt",
        "vendored_contract_schema": VENDORED_SCHEMA,
        "frontend_package_json": "frontend/package.json",
        "frontend_package_lock": "frontend/package-lock.json",
    }
    for key, rel in expected_paths.items():
        recorded = dependency_locks.get(key) or {}
        actual = sha256_file(ROOT / rel)
        if recorded.get("path") != rel or recorded.get("sha256") != actual:
            fail(errors, f"lock snapshot hash for {key} does not match {rel}")
    configs = dependency_locks.get("configs") or {}
    for key, rel in {
        "device_catalog": "configs/devices/catalog.yaml",
        "consoles": "configs/consoles.yaml",
    }.items():
        recorded = configs.get(key) or {}
        if recorded.get("path") != rel or recorded.get("sha256") != sha256_file(ROOT / rel):
            fail(errors, f"lock snapshot config hash for {rel} is stale")
    sbom_record = lock.get("sbom") or {}
    if sbom_record.get("sha256") != sha256_file(sbom_path):
        fail(errors, "lock snapshot sbom.sha256 does not match sbom.cdx.json")
    if sbom_record.get("components") != summary["total"]:
        fail(errors, "lock snapshot sbom.components does not match the SBOM")

    checksums: dict[str, str] = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            fail(errors, f"SHA256SUMS malformed line: {line!r}")
            continue
        checksums[match.group(2)] = match.group(1)
    for name, path in {
        "sbom.cdx.json": sbom_path,
        "lock-snapshot.yaml": lock_path,
    }.items():
        digest = sha256_file(path).split(":", 1)[1]
        if checksums.get(name) != digest:
            fail(errors, f"SHA256SUMS mismatch for {name}")
    if set(checksums) != {"sbom.cdx.json", "lock-snapshot.yaml"}:
        fail(errors, "SHA256SUMS must cover exactly sbom.cdx.json and lock-snapshot.yaml")

    report_path = directory / "acceptance-report.json"
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(errors, f"acceptance-report.json is not valid JSON: {exc}")
        report = {}
    required = {
        "schema_version",
        "date",
        "operator",
        "reviewer",
        "lockfile",
        "scenarios",
        "metrics",
        "result",
        "limitations",
    }
    if not isinstance(report, dict) or set(report) != required:
        fail(errors, "acceptance-report.json fields differ from the v1 schema")
    else:
        if report.get("schema_version") != 1:
            fail(errors, "acceptance-report.json schema_version must be 1")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(report.get("date", ""))):
            fail(errors, "acceptance-report.json date must be YYYY-MM-DD")
        for key in ("operator", "reviewer", "lockfile"):
            if not str(report.get(key, "")).strip():
                fail(errors, f"acceptance-report.json {key} must not be blank")
        if report.get("lockfile") != f"release/{version}/lock-snapshot.yaml":
            fail(errors, "acceptance-report.json lockfile path is not the release snapshot")
        if report.get("result") not in {"pass", "fail", "inconclusive"}:
            fail(errors, "acceptance-report.json result is not allowed")
        scenarios = report.get("scenarios")
        if not isinstance(scenarios, list) or not scenarios:
            fail(errors, "acceptance-report.json scenarios must be a non-empty list")
        else:
            for scenario in scenarios:
                if not isinstance(scenario, dict) or not {
                    "id",
                    "level",
                    "result",
                } <= set(scenario):
                    fail(errors, "acceptance-report.json scenario missing id/level/result")
                    continue
                if scenario.get("level") not in {"L0", "L1", "L2", "L3", "L4", "L5"}:
                    fail(errors, f"acceptance-report.json bad level for {scenario.get('id')!r}")
                if scenario.get("result") not in {"pass", "fail", "inconclusive"}:
                    fail(errors, f"acceptance-report.json bad result for {scenario.get('id')!r}")
        metrics = report.get("metrics")
        if not isinstance(metrics, dict) or any(
            not isinstance(value, (str, int, float, bool)) for value in metrics.values()
        ):
            fail(errors, "acceptance-report.json metrics must map to scalar values")
        limitations = report.get("limitations")
        if not isinstance(limitations, list) or not all(
            isinstance(item, str) for item in limitations
        ):
            fail(errors, "acceptance-report.json limitations must be a list of strings")

    if errors:
        print("RELEASE ARTIFACT CHECK FAILED", file=sys.stderr)
        for item in errors:
            print(f"- {item}", file=sys.stderr)
        return 1
    print(
        f"Release artifacts OK: {version} ({lock.get('channel')}), "
        f"{summary['total']} components, SBOM {sha256_file(sbom_path)[:23]}…"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate", help="write release artifacts")
    gen.add_argument("--channel", choices=["dev", "rc", "stable"], default="rc")
    gen.add_argument("--timestamp", help="UTC ISO-8601 timestamp (default: now)")
    gen.add_argument("--commit", help="40-hex source commit (optional)")
    gen.add_argument("--out-dir", help="output directory (default: release/<VERSION>)")
    gen.set_defaults(func=generate)
    chk = sub.add_parser("check", help="verify committed release artifacts")
    chk.set_defaults(func=lambda _args: check())
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ArtifactError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
