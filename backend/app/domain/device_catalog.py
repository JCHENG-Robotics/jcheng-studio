"""Device catalog for the operator console.

The Studio is device-first: the picker lists the devices this ecosystem knows
about, and each workspace shows the functions that the device capability
profiles enable. This module loads that operator-facing projection from
``configs/devices/catalog.yaml`` and validates it strictly.

Boundary: the catalog is presentation metadata. It is not a device fact source
(``jcheng-devices`` owns those), not a contract (``jcheng-interfaces`` owns
those) and not a runtime authority (``jcheng-system`` owns the per-robot
``robot-profile``). A malformed catalog fails startup rather than degrading to
a guessed device list.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

CATALOG_SCHEMA_VERSION = 1

BINDING_KINDS = {"local_armpi", "gateway_v1", "agx_nrp", "local_workstation", "thor_monitor", "none"}
PLATFORM_STATUSES = {"frozen", "experimental", "planned"}
DATA_STATUSES = {"measured", "partial", "unknown"}
ACCESS_MODES = {"read", "intent", "offline", "static"}
IMPLEMENTATIONS = {"available", "planned"}

_ROUTE_RE = re.compile(r"^[a-z0-9][a-z0-9/-]*$|^$")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class DeviceCatalogError(ValueError):
    """Raised when the device catalog is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class CapabilityDefinition:
    id: str
    title: str
    description: str

    def to_public_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
        }


@dataclass(frozen=True)
class DeviceFunction:
    id: str
    title: str
    route: str
    capability: str
    access: str
    implementation: str
    description: str
    feature_id: str | None = None
    phase: str | None = None
    requires_gateway: bool = False

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "route": self.route,
            "capability": self.capability,
            "access": self.access,
            "implementation": self.implementation,
            "description": self.description,
            "feature_id": self.feature_id,
            "phase": self.phase,
            "requires_gateway": self.requires_gateway,
        }


@dataclass(frozen=True)
class DeviceAccessory:
    id: str
    display_name: str
    note: str
    profile_ref: str
    profile_sha256: str | None = None

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "note": self.note,
            "profile_ref": self.profile_ref,
            "profile_sha256": self.profile_sha256,
        }


@dataclass(frozen=True)
class DeviceJointLimit:
    name: str
    min_deg: float
    max_deg: float
    max_velocity_deg_s: float | None
    verified: bool
    note: str

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "min_deg": self.min_deg,
            "max_deg": self.max_deg,
            "max_velocity_deg_s": self.max_velocity_deg_s,
            "verified": self.verified,
            "note": self.note,
        }


@dataclass(frozen=True)
class DevicePose:
    id: str
    label: str
    joints_deg: tuple[tuple[str, float], ...]
    source: str
    verified: bool = False
    note: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "joints_deg": {name: value for name, value in self.joints_deg},
            "source": self.source,
            "verified": self.verified,
            "note": self.note,
        }


@dataclass(frozen=True)
class DeviceEntry:
    id: str
    display_name: str
    vendor: str
    model: str
    category: str
    platform_status: str
    data_status: str
    summary: str
    profile_ref: str
    profile_sha256: str | None
    profile_version: str | None
    binding_kind: str
    binding_note: str
    capabilities: tuple[str, ...]
    facts: tuple[dict[str, str], ...]
    contexts: tuple[dict[str, str], ...]
    sources: tuple[str, ...]
    functions: tuple[DeviceFunction, ...]
    joints: tuple[DeviceJointLimit, ...] = ()
    poses: tuple[DevicePose, ...] = ()
    accessories: tuple[DeviceAccessory, ...] = ()

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "vendor": self.vendor,
            "model": self.model,
            "category": self.category,
            "platform_status": self.platform_status,
            "data_status": self.data_status,
            "summary": self.summary,
            "profile_ref": self.profile_ref,
            "profile_sha256": self.profile_sha256,
            "profile_version": self.profile_version,
            "binding": {"kind": self.binding_kind, "note": self.binding_note},
            "capabilities": list(self.capabilities),
            "facts": [dict(item) for item in self.facts],
            "contexts": [dict(item) for item in self.contexts],
            "sources": list(self.sources),
            "joints": [joint.to_public_dict() for joint in self.joints],
            "poses": [pose.to_public_dict() for pose in self.poses],
            "accessories": [item.to_public_dict() for item in self.accessories],
            "functions": [item.to_public_dict() for item in self.functions],
        }


@dataclass(frozen=True)
class DeviceCatalog:
    schema_version: int
    catalog_version: str
    default_device: str
    source: str
    capabilities: dict[str, CapabilityDefinition]
    devices: tuple[DeviceEntry, ...]
    catalog_hash: str = ""

    def device_ids(self) -> tuple[str, ...]:
        return tuple(device.id for device in self.devices)

    def get_device(self, device_id: str) -> DeviceEntry | None:
        for device in self.devices:
            if device.id == device_id:
                return device
        return None

    def capability(self, capability_id: str) -> CapabilityDefinition | None:
        return self.capabilities.get(capability_id)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "catalog_version": self.catalog_version,
            "default_device": self.default_device,
            "source": self.source,
            "catalog_hash": self.catalog_hash,
            "capabilities": {
                key: value.to_public_dict() for key, value in self.capabilities.items()
            },
            "devices": [device.to_public_dict() for device in self.devices],
        }


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DeviceCatalogError(message)


def _text(value: Any, label: str) -> str:
    text = str(value).strip() if value is not None else ""
    _require(bool(text), f"{label} must be a non-empty string")
    return text


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _list(value: Any, label: str) -> list[Any]:
    _require(isinstance(value, list), f"{label} must be a list")
    return value


def _mapping(value: Any, label: str) -> dict[str, Any]:
    _require(isinstance(value, dict), f"{label} must be a mapping")
    return value


def _id(value: Any, label: str) -> str:
    text = _text(value, label)
    _require(bool(_ID_RE.match(text)), f"{label} is not a valid identifier: {text!r}")
    return text


def _route(value: Any, label: str) -> str:
    text = "" if value is None else str(value).strip()
    _require(bool(_ROUTE_RE.match(text)), f"{label} is not a valid route: {text!r}")
    return text


def _sha256(value: Any, label: str) -> str | None:
    text = _optional_text(value)
    if text is None:
        return None
    _require(bool(_SHA256_RE.match(text)), f"{label} is not a SHA-256 hex digest")
    return text


def _number(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise DeviceCatalogError(f"{label} must be a number") from exc
    _require(number == number and number not in (float("inf"), float("-inf")), f"{label} must be finite")
    return number


def _facts(value: Any, label: str) -> tuple[dict[str, str], ...]:
    items = _list(value, label) if value is not None else []
    result: list[dict[str, str]] = []
    for index, item in enumerate(items):
        entry = _mapping(item, f"{label}[{index}]")
        result.append(
            {
                "label": _text(entry.get("label"), f"{label}[{index}].label"),
                "value": _text(entry.get("value"), f"{label}[{index}].value"),
            }
        )
    return tuple(result)


def _load_raw(path: Path) -> dict[str, Any]:
    _require(path.is_file(), f"device catalog not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise DeviceCatalogError(f"invalid YAML in {path}: {exc}") from exc
    return _mapping(raw, "catalog root")


def _parse_capabilities(raw: dict[str, Any]) -> dict[str, CapabilityDefinition]:
    result: dict[str, CapabilityDefinition] = {}
    for index, item in enumerate(_list(raw.get("capabilities"), "capabilities")):
        entry = _mapping(item, f"capabilities[{index}]")
        capability = CapabilityDefinition(
            id=_id(entry.get("id"), f"capabilities[{index}].id"),
            title=_text(entry.get("title"), f"capabilities[{index}].title"),
            description=_text(
                entry.get("description"), f"capabilities[{index}].description"
            ),
        )
        _require(
            capability.id not in result,
            f"duplicate capability id: {capability.id}",
        )
        result[capability.id] = capability
    _require(bool(result), "at least one capability is required")
    return result


def _parse_function(
    raw: dict[str, Any], index: int, capabilities: dict[str, CapabilityDefinition]
) -> DeviceFunction:
    label = f"function[{index}]"
    access = _text(raw.get("access"), f"{label}.access")
    _require(access in ACCESS_MODES, f"{label}.access must be one of {sorted(ACCESS_MODES)}")
    implementation = _text(raw.get("implementation", "available"), f"{label}.implementation")
    _require(
        implementation in IMPLEMENTATIONS,
        f"{label}.implementation must be one of {sorted(IMPLEMENTATIONS)}",
    )
    capability = _id(raw.get("capability"), f"{label}.capability")
    _require(
        capability in capabilities,
        f"{label}.capability references an unknown capability: {capability}",
    )
    requires_gateway = bool(raw.get("requires_gateway", False))
    return DeviceFunction(
        id=_id(raw.get("id"), f"{label}.id"),
        title=_text(raw.get("title"), f"{label}.title"),
        route=_route(raw.get("route"), f"{label}.route"),
        capability=capability,
        access=access,
        implementation=implementation,
        description=_text(raw.get("description"), f"{label}.description"),
        feature_id=_optional_text(raw.get("feature_id")),
        phase=_optional_text(raw.get("phase")),
        requires_gateway=requires_gateway,
    )


def _parse_accessory(raw: dict[str, Any], index: int) -> DeviceAccessory:
    label = f"accessory[{index}]"
    return DeviceAccessory(
        id=_id(raw.get("id"), f"{label}.id"),
        display_name=_text(raw.get("display_name"), f"{label}.display_name"),
        note=_text(raw.get("note"), f"{label}.note"),
        profile_ref=_text(raw.get("profile_ref"), f"{label}.profile_ref"),
        profile_sha256=_sha256(raw.get("profile_sha256"), f"{label}.profile_sha256"),
    )


def _parse_joint(raw: dict[str, Any], index: int) -> DeviceJointLimit:
    label = f"joint[{index}]"
    minimum = _number(raw.get("min_deg"), f"{label}.min_deg")
    maximum = _number(raw.get("max_deg"), f"{label}.max_deg")
    _require(minimum <= maximum, f"{label}.min_deg must not exceed max_deg")
    velocity_raw = raw.get("max_velocity_deg_s")
    velocity = (
        _number(velocity_raw, f"{label}.max_velocity_deg_s")
        if velocity_raw is not None
        else None
    )
    return DeviceJointLimit(
        name=_text(raw.get("name"), f"{label}.name"),
        min_deg=minimum,
        max_deg=maximum,
        max_velocity_deg_s=velocity,
        verified=bool(raw.get("verified", False)),
        note=_text(raw.get("note", ""), f"{label}.note") if raw.get("note") else "",
    )


def _parse_pose(
    raw: dict[str, Any], index: int, joint_names: tuple[str, ...]
) -> DevicePose:
    label = f"pose[{index}]"
    pose_id = _id(raw.get("id"), f"{label}.id")
    joints_raw = _mapping(raw.get("joints_deg"), f"{label}.joints_deg")
    pose_joints = tuple(
        (name, _number(value, f"{label}.joints_deg.{name}"))
        for name, value in joints_raw.items()
    )
    _require(bool(pose_joints), f"{label}.joints_deg must not be empty")
    _require(
        tuple(name for name, _ in pose_joints) == joint_names,
        f"{label}.joints_deg must list the device joints in order: {joint_names}",
    )
    return DevicePose(
        id=pose_id,
        label=_text(raw.get("label"), f"{label}.label"),
        joints_deg=pose_joints,
        source=_text(raw.get("source"), f"{label}.source"),
        verified=bool(raw.get("verified", False)),
        note=_text(raw.get("note", ""), f"{label}.note") if raw.get("note") else "",
    )


def _parse_device(
    raw: dict[str, Any], index: int, capabilities: dict[str, CapabilityDefinition]
) -> DeviceEntry:
    label = f"devices[{index}]"
    platform_status = _text(raw.get("platform_status"), f"{label}.platform_status")
    _require(
        platform_status in PLATFORM_STATUSES,
        f"{label}.platform_status must be one of {sorted(PLATFORM_STATUSES)}",
    )
    data_status = _text(raw.get("data_status"), f"{label}.data_status")
    _require(
        data_status in DATA_STATUSES,
        f"{label}.data_status must be one of {sorted(DATA_STATUSES)}",
    )
    binding = _mapping(raw.get("binding"), f"{label}.binding")
    binding_kind = _text(binding.get("kind"), f"{label}.binding.kind")
    _require(
        binding_kind in BINDING_KINDS,
        f"{label}.binding.kind must be one of {sorted(BINDING_KINDS)}",
    )

    capability_ids = tuple(
        _id(item, f"{label}.capabilities[{position}]")
        for position, item in enumerate(_list(raw.get("capabilities"), f"{label}.capabilities"))
    )
    _require(bool(capability_ids), f"{label}.capabilities must not be empty")
    for capability_id in capability_ids:
        _require(
            capability_id in capabilities,
            f"{label}.capabilities references an unknown capability: {capability_id}",
        )
    _require(
        len(set(capability_ids)) == len(capability_ids),
        f"{label}.capabilities contains duplicates",
    )

    functions = tuple(
        _parse_function(_mapping(item, f"{label}.functions[{position}]"), position, capabilities)
        for position, item in enumerate(_list(raw.get("functions"), f"{label}.functions"))
    )
    _require(bool(functions), f"{label}.functions must not be empty")
    function_ids = [function.id for function in functions]
    _require(
        len(set(function_ids)) == len(function_ids),
        f"{label}.functions contains duplicate ids",
    )
    routes = [function.route for function in functions]
    _require(
        len(set(routes)) == len(routes),
        f"{label}.functions contains duplicate routes",
    )

    accessories = tuple(
        _parse_accessory(_mapping(item, f"{label}.accessories[{position}]"), position)
        for position, item in enumerate(_list(raw.get("accessories", []), f"{label}.accessories"))
    )
    joints = tuple(
        _parse_joint(_mapping(item, f"{label}.joints[{position}]"), position)
        for position, item in enumerate(_list(raw.get("joints", []), f"{label}.joints"))
    )
    joint_names = tuple(joint.name for joint in joints)
    poses = tuple(
        _parse_pose(
            _mapping(item, f"{label}.poses[{position}]"), position, joint_names
        )
        for position, item in enumerate(_list(raw.get("poses", []), f"{label}.poses"))
    )
    pose_ids = [pose.id for pose in poses]
    _require(
        len(set(pose_ids)) == len(pose_ids),
        f"{label}.poses contains duplicate ids",
    )

    return DeviceEntry(
        id=_id(raw.get("id"), f"{label}.id"),
        display_name=_text(raw.get("display_name"), f"{label}.display_name"),
        vendor=_text(raw.get("vendor"), f"{label}.vendor"),
        model=_text(raw.get("model"), f"{label}.model"),
        category=_text(raw.get("category"), f"{label}.category"),
        platform_status=platform_status,
        data_status=data_status,
        summary=_text(raw.get("summary"), f"{label}.summary"),
        profile_ref=_text(raw.get("profile_ref"), f"{label}.profile_ref"),
        profile_sha256=_sha256(raw.get("profile_sha256"), f"{label}.profile_sha256"),
        profile_version=_optional_text(raw.get("profile_version")),
        binding_kind=binding_kind,
        binding_note=_text(binding.get("note"), f"{label}.binding.note"),
        capabilities=capability_ids,
        facts=_facts(raw.get("facts"), f"{label}.facts"),
        contexts=_facts(raw.get("contexts"), f"{label}.contexts"),
        sources=tuple(
            _text(item, f"{label}.sources[{position}]")
            for position, item in enumerate(_list(raw.get("sources"), f"{label}.sources"))
        ),
        functions=functions,
        joints=joints,
        poses=poses,
        accessories=accessories,
    )


def load_device_catalog(path: str | Path) -> DeviceCatalog:
    """Load and validate the Studio device catalog."""

    path = Path(path)
    raw = _load_raw(path)
    schema_version = int(raw.get("schema_version", 0))
    _require(
        schema_version == CATALOG_SCHEMA_VERSION,
        f"catalog schema_version must be {CATALOG_SCHEMA_VERSION}, got {schema_version}",
    )

    capabilities = _parse_capabilities(raw)
    devices = tuple(
        _parse_device(_mapping(item, f"devices[{index}]"), index, capabilities)
        for index, item in enumerate(_list(raw.get("devices"), "devices"))
    )
    _require(bool(devices), "at least one device is required")
    device_ids = [device.id for device in devices]
    _require(len(set(device_ids)) == len(device_ids), "devices contains duplicate ids")

    default_device = _id(raw.get("default_device"), "default_device")
    _require(
        default_device in device_ids,
        f"default_device is not registered: {default_device}",
    )

    return DeviceCatalog(
        schema_version=schema_version,
        catalog_version=_text(raw.get("catalog_version"), "catalog_version"),
        default_device=default_device,
        source=_text(raw.get("source"), "source"),
        capabilities=capabilities,
        devices=devices,
        catalog_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
