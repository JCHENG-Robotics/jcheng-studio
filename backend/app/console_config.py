"""Strict loader for the Studio console-router configuration.

The console configuration is Studio deployment metadata. It says which
device-scoped logical backends the router exposes and which transports each
backend may use. It does not define a device fact, a capability, a safety
envelope or a lease; those stay in jcheng-devices and jcheng-system.

The file is validated fail-closed: an unknown device, a duplicate console, a
mock console pointed at a real system gateway, or a PiPER replay console
without its gateway is a startup error, never a guessed console.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .domain.device_catalog import DeviceCatalog

SCHEMA_VERSION = 1
MODES = {"mock", "hardware"}
PIPER_DEVICE_ID = "agilex.piper-x"
ARMPI_DEVICE_ID = "hiwonder.armpi-ultra"
_DEVICE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


class ConsoleCatalogError(ValueError):
    """The console router configuration is missing or inconsistent."""


@dataclass(frozen=True)
class ConsoleConfig:
    device_id: str
    mode: str
    capture: bool = False
    gateway_v1: bool = False
    piper_replay: bool = False
    legacy_gateway: bool = False
    note: str = ""

    def to_public_dict(self, *, active: bool = False) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "mode": self.mode,
            "capture": self.capture,
            "gateway_v1": self.gateway_v1,
            "piper_replay": self.piper_replay,
            "legacy_gateway": self.legacy_gateway,
            "note": self.note,
            "active": active,
        }

    @property
    def motion_capable(self) -> bool:
        """Whether switching to or from this console needs explicit confirmation."""

        return self.mode == "hardware" or self.piper_replay or self.capture


@dataclass(frozen=True)
class ConsoleCatalog:
    schema_version: int
    default_device: str
    consoles: tuple[ConsoleConfig, ...]
    path: Path
    config_hash: str

    def device_ids(self) -> tuple[str, ...]:
        return tuple(console.device_id for console in self.consoles)

    def get(self, device_id: str) -> ConsoleConfig | None:
        for console in self.consoles:
            if console.device_id == device_id:
                return console
        return None

    def to_public_dict(
        self, *, active_device_id: str, context: str = ""
    ) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "default_device": self.default_device,
            "active_device_id": active_device_id,
            "context": context,
            "config_hash": self.config_hash,
            "consoles": [
                console.to_public_dict(active=console.device_id == active_device_id)
                for console in self.consoles
            ],
        }


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ConsoleCatalogError(message)


def _boolean(value: Any, label: str) -> bool:
    if value is None:
        return False
    _require(isinstance(value, bool), f"{label} must be a boolean")
    return bool(value)


def _text(value: Any, label: str, *, optional: bool = False) -> str:
    if value is None:
        if optional:
            return ""
        raise ConsoleCatalogError(f"{label} is required")
    text = str(value).strip()
    if not optional:
        _require(bool(text), f"{label} must be a non-empty string")
    return text


def load_console_catalog(path: str | Path, device_catalog: DeviceCatalog) -> ConsoleCatalog:
    """Load and validate the console configuration against the device catalog."""

    path = Path(path)
    _require(path.is_file(), f"console config not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConsoleCatalogError(f"invalid YAML in {path}: {exc}") from exc
    _require(isinstance(raw, dict), "console config root must be a mapping")

    schema_version = raw.get("schema_version")
    _require(schema_version == SCHEMA_VERSION, f"schema_version must be {SCHEMA_VERSION}")
    default_device = _text(raw.get("default_device"), "default_device")
    _require(
        default_device in device_catalog.device_ids(),
        f"default_device {default_device!r} is not in the device catalog",
    )
    entries = raw.get("consoles")
    _require(isinstance(entries, list), "consoles must be a list")
    _require(1 <= len(entries) <= 8, "consoles must have 1..8 items")

    consoles: list[ConsoleConfig] = []
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        label = f"consoles[{index}]"
        _require(isinstance(entry, dict), f"{label} must be a mapping")
        device_id = _text(entry.get("device_id"), f"{label}.device_id")
        _require(bool(_DEVICE_ID_RE.match(device_id)), f"{label}.device_id is invalid")
        _require(device_id not in seen, f"duplicate console device_id: {device_id}")
        seen.add(device_id)
        _require(
            device_id in device_catalog.device_ids(),
            f"{label}.device_id {device_id!r} is not in the device catalog",
        )
        mode = _text(entry.get("mode"), f"{label}.mode")
        _require(mode in MODES, f"{label}.mode must be mock or hardware")
        console = ConsoleConfig(
            device_id=device_id,
            mode=mode,
            capture=_boolean(entry.get("capture"), f"{label}.capture"),
            gateway_v1=_boolean(entry.get("gateway_v1"), f"{label}.gateway_v1"),
            piper_replay=_boolean(entry.get("piper_replay"), f"{label}.piper_replay"),
            legacy_gateway=_boolean(entry.get("legacy_gateway"), f"{label}.legacy_gateway"),
            note=_text(entry.get("note"), f"{label}.note", optional=True),
        )
        if console.mode == "mock":
            _require(
                not (console.gateway_v1 or console.legacy_gateway or console.piper_replay),
                f"{label}: a mock console must not target a real system gateway",
            )
        if console.legacy_gateway:
            _require(
                console.mode == "hardware",
                f"{label}: legacy_gateway requires mode hardware",
            )
            _require(
                device_id == ARMPI_DEVICE_ID,
                f"{label}: legacy_gateway is only registered for {ARMPI_DEVICE_ID}",
            )
            _require(
                not console.gateway_v1,
                f"{label}: legacy_gateway and gateway_v1 are mutually exclusive",
            )
        if console.gateway_v1 or console.piper_replay:
            _require(
                console.mode == "hardware",
                f"{label}: gateway_v1/piper_replay requires mode hardware",
            )
        if console.piper_replay:
            _require(
                console.gateway_v1,
                f"{label}: piper_replay requires gateway_v1",
            )
            _require(
                device_id == PIPER_DEVICE_ID,
                f"{label}: piper_replay is only registered for {PIPER_DEVICE_ID}",
            )
        consoles.append(console)

    _require(
        default_device in seen,
        f"default_device {default_device!r} has no console entry",
    )
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return ConsoleCatalog(
        schema_version=SCHEMA_VERSION,
        default_device=default_device,
        consoles=tuple(consoles),
        path=path,
        config_hash=digest,
    )
