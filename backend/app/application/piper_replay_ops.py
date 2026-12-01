"""PiPER X replay surface operations.

The Studio forwards two operator intents to the system PiPER gateway:
``validate`` (preview) and ``execute`` (supervised replay). When the caller
does not supply a lease, the Studio asks the system gateway for a short-lived
lease for the duration of the call and releases it afterwards; the system
remains the lease authority. An operator-supplied lease id and holder still
take precedence (headless tools). A Studio-side preview token binds the
approved trajectory hash and holder to the execute call so a blind or swapped
execution is refused.

Trajectories are Studio-local JSON files (outside git). The operator imports an
exported teach episode or generates a measured-relative smoke plan; the system
gateway remains the authority for limits, start pose, per-frame confirmation
and the stop latch. Stop is the existing system stop proxy
(``POST /api/teleop/stop``); this module does not add a second stop path.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..adapters.capture_web import CaptureWebError
from ..adapters.piper_replay import (
    PiperReplayClient,
    PiperReplayError,
    trajectory_command,
)
from ..errors import ServiceError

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
PREVIEW_TTL_S = 300.0
MAX_TRAJECTORY_ID = 64
MAX_LEASE_ID = 128
# Lease windows requested from the system gateway. The bounds mirror
# jcheng_system_core.authority (deadman <= 60 s, ttl <= 300 s). A preview only
# needs a fence while the system pre-checks the command; execute needs the
# deadman to outlive the blocking motion, because the arbiter re-checks the
# lease after the bus read without refreshing the heartbeat.
VALIDATE_LEASE_TTL_MS = 30_000
VALIDATE_LEASE_DEADMAN_MS = 10_000
EXECUTE_LEASE_DEADMAN_MARGIN_MS = 20_000
EXECUTE_LEASE_TTL_MARGIN_MS = 20_000
MAX_LEASE_DEADMAN_MS = 60_000
MAX_LEASE_TTL_MS = 300_000
DEFAULT_LEASE_HOLDER = "jcheng-studio"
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


class PiperReplayOperations:
    # ---------------------------------------------------------------- helpers
    def _piper_client(self) -> PiperReplayClient:
        if not self.settings.piper_replay_enabled:
            raise ServiceError(
                "PIPER_REPLAY_DISABLED",
                "the PiPER replay surface is not enabled; set "
                "ARMPI_PIPER_REPLAY=1 with ARMPI_GATEWAY_V1_URL/TOKEN",
                status_code=409,
            )
        client = getattr(self, "_piper_replay_client", None)
        if client is None:
            url = self.settings.gateway_v1_url
            if not url:
                raise ServiceError(
                    "PIPER_REPLAY_DISABLED",
                    "ARMPI_GATEWAY_V1_URL is not configured",
                    status_code=409,
                )
            try:
                client = PiperReplayClient(
                    url,
                    token=self.settings.gateway_v1_token,
                    timeout_s=self.settings.piper_replay_timeout_s,
                )
            except ValueError as exc:
                raise ServiceError(
                    "PIPER_REPLAY_CONFIG", str(exc), status_code=409
                ) from exc
            self._piper_replay_client = client
        return client

    @staticmethod
    def _piper_error(exc: PiperReplayError) -> ServiceError:
        if exc.status is None:
            return ServiceError(
                "PIPER_GATEWAY_UNREACHABLE",
                str(exc),
                status_code=503,
                details={"error": exc.to_public_dict()},
            )
        status = 404 if exc.status == 404 else 409
        return ServiceError(
            "PIPER_GATEWAY_ERROR",
            str(exc),
            status_code=status,
            details={"error": exc.to_public_dict()},
        )

    def _record_piper(
        self,
        kind: str,
        status: str,
        details: dict[str, Any],
        error: str | None = None,
    ) -> None:
        try:
            self._append(
                self._event(kind, "piper-replay"[:64], "api", status, error, details)
            )
        except ServiceError:
            return

    @staticmethod
    def _check_ids(trajectory_id: str, lease_id: str = "", holder: str = "") -> None:
        if not trajectory_id.strip() or len(trajectory_id) > MAX_TRAJECTORY_ID:
            raise ServiceError(
                "REPLAY_INVALID", "trajectory_id must be 1..64 chars", status_code=400
            )
        if len(lease_id) > MAX_LEASE_ID:
            raise ServiceError(
                "REPLAY_INVALID", "lease_id must be at most 128 chars", status_code=400
            )
        if len(holder) > MAX_LEASE_ID:
            raise ServiceError(
                "REPLAY_INVALID", "holder must be at most 128 chars", status_code=400
            )

    @staticmethod
    def _lease_pair(lease_id: str, holder: str) -> tuple[str, str] | None:
        """Return the explicit lease pair, or None to request one from the system."""
        lease_id = lease_id.strip()
        holder = holder.strip()
        if not lease_id and not holder:
            return None
        if not lease_id or not holder:
            raise ServiceError(
                "REPLAY_INVALID",
                "lease_id and holder must be supplied together",
                status_code=400,
            )
        return lease_id, holder

    def _lease_holder(self) -> str:
        holder = str(
            getattr(self.settings, "piper_replay_lease_holder", "") or ""
        ).strip()
        return holder or DEFAULT_LEASE_HOLDER

    @staticmethod
    def _execute_lease_window_ms(duration_s: float) -> tuple[int, int]:
        """(ttl_ms, deadman_ms) for one supervised execute."""
        deadman = min(
            MAX_LEASE_DEADMAN_MS,
            max(
                VALIDATE_LEASE_DEADMAN_MS,
                int(math.ceil(duration_s * 1000.0)) + EXECUTE_LEASE_DEADMAN_MARGIN_MS,
            ),
        )
        ttl = min(MAX_LEASE_TTL_MS, deadman + EXECUTE_LEASE_TTL_MARGIN_MS)
        return ttl, deadman

    def _release_piper_lease(
        self, client: PiperReplayClient, lease: dict[str, Any], holder: str
    ) -> bool:
        """Best-effort release of a Studio-requested lease; never raises."""
        lease_id = str(lease.get("lease_id", ""))
        if not lease_id:
            return False
        try:
            released = client.release_lease(lease_id, holder=holder)
        except PiperReplayError as exc:
            self._record_piper(
                "PIPER_REPLAY_LEASE_RELEASE",
                "failed",
                {
                    "lease_id": lease_id,
                    "holder": holder,
                    "error": exc.to_public_dict(),
                },
                "LEASE_RELEASE_FAILED",
            )
            return False
        self._record_piper(
            "PIPER_REPLAY_LEASE_RELEASE",
            "released" if released else "not_released",
            {"lease_id": lease_id, "holder": holder},
            None if released else "LEASE_NOT_RELEASED",
        )
        return released

    def _abandoned_piper_leases(self) -> list[dict[str, Any]]:
        leases = getattr(self, "_piper_abandoned_leases", None)
        if leases is None:
            leases = []
            self._piper_abandoned_leases = leases
        return leases

    def _hold_piper_lease(self, lease: dict[str, Any], holder: str) -> None:
        """Keep a Studio-requested lease after an unknown outcome.

        Releasing it while the system may still be executing makes the
        executor's per-frame lease gate abort the motion and take the
        no-feedback quick-stop path, which can leave the unbraked arm outside
        the envelope. Holding the lease lets the bounded, already-validated
        motion finish; the lease then expires by its TTL (or is released by the
        next Studio call).
        """
        lease_id = str(lease.get("lease_id", ""))
        if not lease_id:
            return
        self._abandoned_piper_leases().append(
            {"lease_id": lease_id, "holder": holder}
        )
        self._record_piper(
            "PIPER_REPLAY_LEASE_HELD",
            "held",
            {"lease_id": lease_id, "holder": holder},
            "INTENT_OUTCOME_UNKNOWN",
        )

    def _release_abandoned_piper_leases(self, client: PiperReplayClient) -> None:
        """Best-effort release of leases held after a previous unknown outcome."""
        for item in list(self._abandoned_piper_leases()):
            try:
                client.release_lease(item["lease_id"], holder=item["holder"])
            except PiperReplayError:
                continue
            self._abandoned_piper_leases().remove(item)
            self._record_piper(
                "PIPER_REPLAY_LEASE_RELEASE",
                "released",
                {"lease_id": item["lease_id"], "holder": item["holder"]},
            )

    @staticmethod
    def _confirm_phrase(trajectory: dict[str, Any]) -> str:
        return (
            f"RUN {trajectory['id']} {trajectory['point_count']}wp "
            f"{trajectory['duration_s']:.1f}s"
        )

    def _previews(self) -> dict[str, dict[str, Any]]:
        previews = getattr(self, "_piper_previews", None)
        if previews is None:
            previews = {}
            self._piper_previews = previews
        return previews

    # ------------------------------------------------------------ capture guard
    def _capture_status(self) -> dict[str, Any] | None:
        client = getattr(self, "capture", None)
        if client is None:
            return None
        try:
            return client.status()
        except (CaptureWebError, OSError):
            return None

    def _capture_connected(self) -> bool:
        status = self._capture_status()
        return bool(status and status.get("connected"))

    # ------------------------------------------------------------- local store
    def _trajectory_dir(self) -> Path:
        directory = Path(self.settings.piper_replay_trajectory_dir).expanduser()
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def _read_document(self, trajectory_id: str) -> dict[str, Any]:
        if not _TRAJECTORY_ID_RE.match(trajectory_id):
            raise ServiceError(
                "REPLAY_INVALID", "invalid trajectory id", status_code=400
            )
        path = self._trajectory_dir() / f"{trajectory_id}.json"
        if not path.is_file():
            raise ServiceError(
                "REPLAY_NOT_FOUND",
                f"trajectory {trajectory_id!r} is not in the Studio store",
                status_code=404,
            )
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            return _validate_document(document, expected_id=trajectory_id)
        except (OSError, json.JSONDecodeError, TrajectoryDocumentError) as exc:
            raise ServiceError(
                "REPLAY_INVALID_STORE",
                f"{path.name}: {exc}",
                status_code=409,
            ) from exc

    def piper_replay_trajectories(self) -> dict[str, Any]:
        directory = self._trajectory_dir()
        items: list[dict[str, Any]] = []
        for path in sorted(
            directory.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True
        ):
            try:
                document = _validate_document(
                    json.loads(path.read_text(encoding="utf-8")),
                    expected_id=path.stem,
                )
                items.append(_summary(document))
            except (OSError, json.JSONDecodeError, TrajectoryDocumentError) as exc:
                items.append({"id": path.stem, "valid": False, "error": str(exc)})
        return {
            "directory": str(directory),
            "count": len(items),
            "items": items,
        }

    def piper_replay_trajectory(self, trajectory_id: str) -> dict[str, Any]:
        return self._read_document(trajectory_id)

    def piper_replay_import(self, document: Any) -> dict[str, Any]:
        try:
            normalized = _validate_document(document)
        except TrajectoryDocumentError as exc:
            raise ServiceError("REPLAY_INVALID", str(exc), status_code=400) from exc
        path = self._trajectory_dir() / f"{normalized['id']}.json"
        if path.is_file():
            raise ServiceError(
                "REPLAY_EXISTS",
                f"trajectory {normalized['id']!r} already exists; use a new id",
                status_code=409,
            )
        payload = {
            "schema_version": 1,
            "id": normalized["id"],
            "name": normalized["name"],
            "joint_names": normalized["joint_names"],
            "unit": "rad",
            "points": normalized["points"],
            "source": normalized["source"],
            "created_at": normalized["provenance"]["created_at"]
            or datetime.now(timezone.utc).isoformat(),
            "operator": normalized["provenance"]["operator"],
            "source_sha256": normalized["provenance"]["source_sha256"],
        }
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return _summary(_validate_document(payload, expected_id=normalized["id"]))

    def piper_replay_smoke(self) -> dict[str, Any]:
        """Create a 4-waypoint measured-relative smoke plan in the local store."""
        client = self._piper_client()
        try:
            state = client.state()
        except PiperReplayError as exc:
            raise self._piper_error(exc) from exc
        names = [str(name) for name in state.get("joint_names", [])]
        positions = [float(value) for value in state.get("positions", [])]
        if names != list(JOINT_NAMES) or len(positions) != len(JOINT_NAMES):
            raise ServiceError(
                "REPLAY_INVALID_STATE",
                "gateway state does not have the six PiPER joints in order",
                status_code=409,
            )
        delta = math.radians(2.0)
        start = list(positions)
        targets = [list(start)]
        for joint in ("joint1", "joint5", "joint6"):
            index = JOINT_NAMES.index(joint)
            target = list(targets[-1])
            for direction in (1.0, -1.0):
                candidate = list(target)
                candidate[index] += direction * delta
                lower, upper = FIRMWARE_ENVELOPE_DEG[joint]
                if (
                    lower - ENVELOPE_TOLERANCE_DEG
                    <= math.degrees(candidate[index])
                    <= upper + ENVELOPE_TOLERANCE_DEG
                ):
                    target = candidate
                    break
            else:
                raise ServiceError(
                    "REPLAY_ENVELOPE",
                    f"{joint} cannot move 2 deg without leaving the firmware envelope",
                    status_code=409,
                )
            targets.append(target)
        targets.append(list(start))
        points = [
            {"positions": values, "time_from_start": index * 2.0}
            for index, values in enumerate(targets)
        ]
        name = datetime.now(timezone.utc).strftime("smoke-%Y%m%dT%H%M%SZ")
        document = {
            "schema_version": 1,
            "id": name,
            "name": name,
            "joint_names": list(JOINT_NAMES),
            "unit": "rad",
            "points": points,
            "source": {
                "kind": "smoke_plan",
                "dataset": "",
                "episode": None,
                "task": "system-path smoke replay",
                "unit": "rad",
            },
            "created_at": datetime.now(timezone.utc).isoformat(),
            "operator": "studio",
        }
        return self.piper_replay_import(document)

    def piper_replay_pose_plan(self, pose_id: str) -> dict[str, Any]:
        """Create a measured-to-registered-pose trajectory in the local store.

        The plan is a two-point joint-space move from the live measured pose to
        the catalog pose at a bounded speed. It is only a stored trajectory:
        the operator still previews it and presses execute, where the Studio
        requests the short-lived lease. The system gateway re-checks the
        measured start pose, limits and the stop latch.
        """
        client = self._piper_client()
        device = self.device_catalog.get_device(self.settings.device_id)
        if device is None or device.binding_kind != "gateway_v1":
            raise ServiceError(
                "REPLAY_WRONG_DEVICE",
                "registered poses belong to the gateway-bound PiPER device",
                status_code=409,
                details={"device_id": self.settings.device_id},
            )
        pose = next((item for item in device.poses if item.id == pose_id), None)
        if pose is None:
            raise ServiceError(
                "REPLAY_POSE_NOT_FOUND",
                f"pose is not registered on {device.id}: {pose_id}",
                status_code=404,
                details={"pose_id": pose_id, "known": [item.id for item in device.poses]},
            )
        try:
            state = client.state()
        except PiperReplayError as exc:
            raise self._piper_error(exc) from exc
        if state.get("fresh") is False:
            raise ServiceError(
                "REPLAY_STALE_STATE",
                "the gateway measured state is not fresh; refusing to plan from it",
                status_code=409,
            )
        names = [str(name) for name in state.get("joint_names", [])]
        positions = [float(value) for value in state.get("positions", [])]
        if names != list(JOINT_NAMES) or len(positions) != len(JOINT_NAMES):
            raise ServiceError(
                "REPLAY_INVALID_STATE",
                "gateway state does not have the six PiPER joints in order",
                status_code=409,
            )
        target_deg = dict(pose.joints_deg)
        target = [math.radians(float(target_deg[name])) for name in JOINT_NAMES]
        deltas = [
            abs(math.degrees(end) - math.degrees(start))
            for start, end in zip(positions, target)
        ]
        duration = max(
            POSE_PLAN_MIN_DURATION_S, math.ceil(max(deltas) / POSE_PLAN_SPEED_DEG_S * 10) / 10
        )
        if duration > MAX_DURATION_S:
            raise ServiceError(
                "REPLAY_POSE_TOO_FAR",
                f"moving to {pose.label} would need {duration:.1f}s, above the "
                f"{MAX_DURATION_S:.0f}s limit",
                status_code=409,
            )
        name = (
            "pose-" + pose.id[:20] + "-"
            + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        )
        document = {
            "schema_version": 1,
            "id": name,
            "name": f"{pose.label} ({pose.id})",
            "joint_names": list(JOINT_NAMES),
            "unit": "rad",
            "points": [
                {"positions": list(positions), "time_from_start": 0.0},
                {"positions": target, "time_from_start": duration},
            ],
            "source": {
                "kind": "registered_pose",
                "dataset": "",
                "episode": None,
                "task": f"到达 {pose.label}（{pose.id}）",
                "unit": "rad",
            },
            "created_at": datetime.now(timezone.utc).isoformat(),
            "operator": "studio",
            "source_sha256": f"sha256:{self.device_catalog.catalog_hash}",
        }
        summary = self.piper_replay_import(document)
        self._record_piper(
            "piper-pose-plan",
            "ok",
            {
                "pose_id": pose.id,
                "trajectory_id": summary["id"],
                "duration_s": summary["duration_s"],
            },
        )
        return summary

    # ----------------------------------------------------------------- status
    def piper_replay_status(self) -> dict[str, Any]:
        if not self.settings.piper_replay_enabled:
            return {
                "enabled": False,
                "configured": bool(self.settings.gateway_v1_url),
                "reachable": False,
                "ready": False,
                "error": {
                    "code": "PIPER_REPLAY_DISABLED",
                    "message": "set ARMPI_PIPER_REPLAY=1 to enable the replay surface",
                },
            }
        try:
            client = self._piper_client()
            contract = client.contract().get("contract", {})
            state = client.state()
            safety = client.safety()
            health = client.health()
        except PiperReplayError as exc:
            return {
                "enabled": True,
                "configured": True,
                "reachable": False,
                "ready": False,
                "error": exc.to_public_dict(),
            }
        except ServiceError as exc:
            return {
                "enabled": True,
                "configured": bool(self.settings.gateway_v1_url),
                "reachable": False,
                "ready": False,
                "error": {"code": exc.code, "message": exc.message},
            }
        capture = self._capture_status()
        capture_connected = bool(capture and capture.get("connected"))
        return {
            "enabled": True,
            "configured": True,
            "reachable": True,
            "ready": bool(
                state.get("fresh")
                and not safety.get("stop_latched")
                and safety.get("state") not in {"STOP_LATCHED", "FAULT"}
                and not capture_connected
            ),
            "health_status": health.get("status"),
            "contract": contract,
            "contract_hash": contract.get("contract_hash"),
            "state": state,
            "safety": safety,
            "capture_connected": capture_connected,
            "capture_mode": capture.get("mode") if capture else None,
            "trajectory_dir": str(self._trajectory_dir()),
        }

    # -------------------------------------------------------------- validate
    def piper_replay_validate(
        self, *, trajectory_id: str, lease_id: str = "", holder: str = ""
    ) -> dict[str, Any]:
        self._check_ids(trajectory_id, lease_id, holder)
        explicit_lease = self._lease_pair(lease_id, holder)
        client = self._piper_client()
        trajectory = self._read_document(trajectory_id)
        contract: dict[str, Any] = {}
        acquired: dict[str, Any] | None = None
        auto_lease = explicit_lease is None
        try:
            contract = client.contract()["contract"]
            if explicit_lease is not None:
                lease_id, holder = explicit_lease
            else:
                holder = self._lease_holder()
                acquired = client.acquire_lease(
                    contract=contract,
                    holder=holder,
                    ttl_ms=VALIDATE_LEASE_TTL_MS,
                    deadman_ms=VALIDATE_LEASE_DEADMAN_MS,
                )
                lease_id = str(acquired.get("lease_id", ""))
            command = trajectory_command(
                contract=contract,
                trajectory=trajectory,
                lease_id=lease_id,
                holder=holder,
                source="jcheng-studio:piper-replay",
                intent_id=f"intent-{secrets.token_hex(6)}",
                idempotency_key=f"idem-{secrets.token_hex(8)}",
            )
            validation = client.validate(command)
        except PiperReplayError as exc:
            raise self._piper_error(exc) from exc
        finally:
            if acquired is not None:
                self._release_piper_lease(client, acquired, holder)
        details = {
            "trajectory_id": trajectory_id,
            "lease_id": lease_id,
            "holder": holder,
            "lease_auto": auto_lease,
            "points_sha256": trajectory.get("points_sha256"),
            "approved": bool(validation.get("approved")),
            "reason_code": validation.get("reason_code"),
        }
        self._record_piper(
            "PIPER_REPLAY_VALIDATE",
            "accepted" if validation.get("approved") else "rejected",
            details,
            None if validation.get("approved") else "INTENT_REJECTED",
        )
        if not validation.get("approved"):
            raise ServiceError(
                "INTENT_REJECTED",
                str(validation.get("reason_code") or "validation rejected"),
                status_code=409,
                details={"validation": validation},
            )
        token = secrets.token_urlsafe(24)
        expires_at = time.time() + PREVIEW_TTL_S
        self._previews()[token] = {
            "trajectory_id": trajectory_id,
            "points_sha256": trajectory.get("points_sha256"),
            # An auto lease is released right after the preview, so it is not
            # bound to the preview; execute requests a fresh one.
            "lease_id": "" if auto_lease else lease_id,
            "holder": holder,
            "auto_lease": auto_lease,
            "expires_at": expires_at,
        }
        return {
            "approved": True,
            "trajectory": {
                "id": trajectory["id"],
                "point_count": trajectory["point_count"],
                "duration_s": trajectory["duration_s"],
                "points_sha256": trajectory.get("points_sha256"),
                "source": trajectory.get("source"),
            },
            "validation": validation,
            "preview_token": token,
            "confirm_phrase": self._confirm_phrase(trajectory),
            "expires_at": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(expires_at)
            ),
            "contract_hash": contract.get("contract_hash"),
            "lease": {"auto": auto_lease, "holder": holder},
        }

    # --------------------------------------------------------------- execute
    def piper_replay_execute(
        self,
        *,
        trajectory_id: str,
        lease_id: str = "",
        holder: str = "",
        preview_token: str,
        confirm: str,
    ) -> dict[str, Any]:
        self._check_ids(trajectory_id, lease_id, holder)
        explicit_lease = self._lease_pair(lease_id, holder)
        previews = self._previews()
        preview = previews.pop(preview_token, None)
        if preview is None:
            raise ServiceError(
                "REPLAY_PREVIEW_REQUIRED",
                "validate the trajectory first; the preview token is missing or used",
                status_code=409,
            )
        if preview["expires_at"] < time.time():
            raise ServiceError(
                "REPLAY_PREVIEW_EXPIRED",
                "the preview token expired; validate again",
                status_code=409,
            )
        auto_lease = bool(preview.get("auto_lease"))
        if preview["trajectory_id"] != trajectory_id:
            raise ServiceError(
                "REPLAY_PREVIEW_MISMATCH",
                "the preview does not match this trajectory",
                status_code=409,
            )
        if auto_lease:
            if explicit_lease is not None:
                raise ServiceError(
                    "REPLAY_PREVIEW_MISMATCH",
                    "the preview requested a Studio lease; do not supply one",
                    status_code=409,
                )
            holder = str(preview["holder"])
        else:
            if (
                explicit_lease is None
                or preview["lease_id"] != explicit_lease[0]
                or preview["holder"] != explicit_lease[1]
            ):
                raise ServiceError(
                    "REPLAY_PREVIEW_MISMATCH",
                    "the preview does not match this lease or holder",
                    status_code=409,
                )
            lease_id, holder = explicit_lease
        trajectory = self._read_document(trajectory_id)
        if trajectory.get("points_sha256") != preview["points_sha256"]:
            raise ServiceError(
                "REPLAY_PREVIEW_MISMATCH",
                "the trajectory changed since the preview; validate again",
                status_code=409,
            )
        expected = self._confirm_phrase(trajectory)
        if confirm.strip() != expected:
            raise ServiceError(
                "REPLAY_CONFIRM_MISMATCH",
                f"confirmation must be {expected!r}",
                status_code=409,
            )
        if self._capture_connected():
            raise ServiceError(
                "REPLAY_CAPTURE_CONNECTED",
                "the capture service is connected and owns the same arm; "
                "stop or disconnect it before a replay",
                status_code=409,
            )
        client = self._piper_client()
        self._release_abandoned_piper_leases(client)
        try:
            contract = client.contract()["contract"]
        except PiperReplayError as exc:
            raise self._piper_error(exc) from exc
        acquired: dict[str, Any] | None = None
        if auto_lease:
            ttl_ms, deadman_ms = self._execute_lease_window_ms(
                float(trajectory["duration_s"])
            )
            try:
                acquired = client.acquire_lease(
                    contract=contract,
                    holder=holder,
                    ttl_ms=ttl_ms,
                    deadman_ms=deadman_ms,
                )
            except PiperReplayError as exc:
                raise self._piper_error(exc) from exc
            lease_id = str(acquired.get("lease_id", ""))
        command = trajectory_command(
            contract=contract,
            trajectory=trajectory,
            lease_id=lease_id,
            holder=holder,
            source="jcheng-studio:piper-replay",
            intent_id=f"intent-{secrets.token_hex(6)}",
            idempotency_key=f"idem-{secrets.token_hex(8)}",
        )
        details = {
            "trajectory_id": trajectory_id,
            "lease_id": lease_id,
            "holder": holder,
            "lease_auto": auto_lease,
            "points_sha256": trajectory.get("points_sha256"),
            "confirm": expected,
        }
        keep_lease = False
        try:
            if acquired is not None:
                # The preview's lease was released after the preview, so the
                # fresh lease must pass the system pre-check before executing.
                try:
                    validation = client.validate(command)
                except PiperReplayError as exc:
                    raise self._piper_error(exc) from exc
                if not validation.get("approved"):
                    self._record_piper(
                        "PIPER_REPLAY_VALIDATE",
                        "rejected",
                        details,
                        "INTENT_REJECTED",
                    )
                    raise ServiceError(
                        "INTENT_REJECTED",
                        str(validation.get("reason_code") or "validation rejected"),
                        status_code=409,
                        details={"validation": validation},
                    )
            result = client.execute(
                command, idempotency_key=command["idempotency_key"]
            )
        except PiperReplayError as exc:
            # The transport failed while the system may still be executing.
            # Releasing now would make the executor's per-frame lease gate
            # abort the motion and take the no-feedback quick-stop path (the
            # arm can sag); keep the lease and let the bounded motion finish.
            keep_lease = True
            self._record_piper(
                "PIPER_REPLAY_UNKNOWN",
                "unknown",
                {**details, "error": exc.to_public_dict()},
                "INTENT_OUTCOME_UNKNOWN",
            )
            raise ServiceError(
                "INTENT_OUTCOME_UNKNOWN",
                "the replay outcome is unknown; do not retry, inspect the arm "
                f"and the gateway evidence ({exc})",
                status_code=503,
                details={"error": exc.to_public_dict()},
            ) from exc
        finally:
            if acquired is not None:
                if keep_lease:
                    self._hold_piper_lease(acquired, holder)
                else:
                    self._release_piper_lease(client, acquired, holder)
        outcome = str(result.get("outcome"))
        self._record_piper(
            "PIPER_REPLAY_EXECUTE",
            "completed" if outcome == "COMPLETED" else outcome.lower(),
            {**details, "result": result},
            None if outcome == "COMPLETED" else str(result.get("reason_code")),
        )
        return {
            "trajectory_id": trajectory_id,
            "points_sha256": trajectory.get("points_sha256"),
            "lease": {"auto": auto_lease, "holder": holder},
            "result": result,
        }
