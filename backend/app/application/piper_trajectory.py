"""PiPER replay trajectory document validation, envelope and hashing.

Pure functions extracted from ``piper_replay_ops`` so trajectory shape,
firmware-envelope and hashing rules live in one place.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

JOINT_NAMES = ("joint1", "joint2", "joint3", "joint4", "joint5", "joint6")
# Firmware command envelope (R38): the vendor firmware clamps targets outside
# these values even with the SDK software limit off. The system profile uses
# the URDF limits, which are wider for j5; this local check keeps a Studio
# trajectory inside what the firmware will actually accept.
FIRMWARE_ENVELOPE_DEG: dict[str, tuple[float, float]] = {
    "joint1": (-150.0, 150.0),
    "joint2": (0.0, 180.0),
    "joint3": (-170.0, 0.0),
    "joint4": (-100.0, 100.0),
    "joint5": (-70.0, 70.0),
    "joint6": (-120.0, 120.0),
}
ENVELOPE_TOLERANCE_DEG = 0.25
MAX_WAYPOINTS = 20
MAX_DURATION_S = 30.0
POSE_PLAN_SPEED_DEG_S = 3.0
POSE_PLAN_MIN_DURATION_S = 2.0

_TRAJECTORY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

class TrajectoryDocumentError(ValueError):
    """A Studio-local replay trajectory is malformed or outside the envelope."""


def _finite(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise TrajectoryDocumentError(f"{label} must be a number") from exc
    if number != number or number in (float("inf"), float("-inf")):
        raise TrajectoryDocumentError(f"{label} must be finite")
    return number


def _canonical_points(joint_names: list[str], points: list[dict[str, Any]]) -> str:
    payload = {
        "joint_names": list(joint_names),
        "points": [
            {
                "positions": [float(value) for value in point["positions"]],
                "time_from_start": float(point["time_from_start"]),
            }
            for point in points
        ],
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_document(
    document: Any, *, expected_id: str | None = None
) -> dict[str, Any]:
    if not isinstance(document, dict):
        raise TrajectoryDocumentError("trajectory must be a JSON object")
    if int(document.get("schema_version", 0)) != 1:
        raise TrajectoryDocumentError("schema_version must be 1")
    trajectory_id = str(document.get("id", "")).strip()
    if not _TRAJECTORY_ID_RE.match(trajectory_id):
        raise TrajectoryDocumentError(
            "id must be 1..64 chars: letters, digits, '.', '_' or '-'"
        )
    if expected_id is not None and trajectory_id != expected_id:
        raise TrajectoryDocumentError("id does not match the requested trajectory")
    joint_names = [str(name) for name in document.get("joint_names", [])]
    if joint_names != list(JOINT_NAMES):
        raise TrajectoryDocumentError(
            f"joint_names must be exactly {list(JOINT_NAMES)}"
        )
    if str(document.get("unit", "")) != "rad":
        raise TrajectoryDocumentError("unit must be 'rad'")
    points = document.get("points")
    if not isinstance(points, list) or not 2 <= len(points) <= MAX_WAYPOINTS:
        raise TrajectoryDocumentError(
            f"points must be 2..{MAX_WAYPOINTS} items"
        )
    normalized: list[dict[str, Any]] = []
    previous_time = -1.0
    for index, point in enumerate(points):
        if not isinstance(point, dict):
            raise TrajectoryDocumentError(f"point {index} must be an object")
        positions = point.get("positions")
        if not isinstance(positions, list) or len(positions) != len(JOINT_NAMES):
            raise TrajectoryDocumentError(
                f"point {index} must have {len(JOINT_NAMES)} positions"
            )
        values = [
            _finite(value, f"point {index} {joint}")
            for joint, value in zip(JOINT_NAMES, positions)
        ]
        for name, value in zip(JOINT_NAMES, values):
            lower, upper = FIRMWARE_ENVELOPE_DEG[name]
            value_deg = math.degrees(value)
            if not (
                lower - ENVELOPE_TOLERANCE_DEG
                <= value_deg
                <= upper + ENVELOPE_TOLERANCE_DEG
            ):
                raise TrajectoryDocumentError(
                    f"point {index} {name}={value_deg:+.2f} deg is outside the "
                    "firmware envelope"
                )
        offset = _finite(
            point.get("time_from_start", 0.0),
            f"point {index} time_from_start",
        )
        if index == 0 and offset != 0.0:
            raise TrajectoryDocumentError("the first point time must be 0")
        if index > 0 and offset <= previous_time:
            raise TrajectoryDocumentError(f"point {index} time is not increasing")
        previous_time = offset
        normalized.append({"positions": values, "time_from_start": offset})
    duration = normalized[-1]["time_from_start"]
    if duration > MAX_DURATION_S:
        raise TrajectoryDocumentError(
            f"duration {duration:.1f}s exceeds {MAX_DURATION_S:.0f}s"
        )
    source = document.get("source") if isinstance(document.get("source"), dict) else {}
    return {
        "schema_version": 1,
        "id": trajectory_id,
        "name": str(document.get("name") or trajectory_id),
        "joint_names": joint_names,
        "unit": "rad",
        "points": normalized,
        "point_count": len(normalized),
        "duration_s": duration,
        "source": {
            "kind": str(source.get("kind", "")),
            "dataset": str(source.get("dataset", "")),
            "episode": source.get("episode"),
            "task": str(source.get("task", "")),
            "unit": str(source.get("unit", "")),
        },
        "provenance": {
            "created_at": str(document.get("created_at", "")),
            "operator": str(document.get("operator", "")),
            "source_sha256": str(document.get("source_sha256", "")),
        },
        "points_sha256": _canonical_points(joint_names, normalized),
    }


def _summary(document: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": document["id"],
        "name": document["name"],
        "valid": True,
        "point_count": document["point_count"],
        "duration_s": document["duration_s"],
        "source": document["source"],
        "points_sha256": document["points_sha256"],
    }
