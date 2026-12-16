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
import logging
import math
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..adapters.capture_web import CaptureWebError
from ..adapters.gateway_v1 import EXPECTED_CONTRACT_HASH
from ..adapters.piper_replay import (
    PiperReplayClient,
    PiperReplayError,
    trajectory_command,
)
from ..contract_schema import (
    ContractSchemaError,
    SCHEMA_SHA256,
    SCHEMA_SOURCE,
    validate_motion_command,
)
from ..errors import ServiceError, StorageError

LOGGER = logging.getLogger(__name__)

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
# Read-only status probes must fail fast: they run while the console switch
# lock is held and a wedged gateway must not freeze the whole router.
STATUS_PROBE_TIMEOUT_S = 2.0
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
MAX_TRAJECTORY_DOCUMENT_BYTES = 1_048_576
MAX_PREVIEWS = 64
MAX_CONSUMED_PREVIEWS = 128
_TRAJECTORY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Capture-service observations. Only a recent, valid "disconnected" response
# may pass; an exception or a malformed payload is UNKNOWN and fails closed.
CAPTURE_CONNECTED = "CONNECTED"
CAPTURE_DISCONNECTED_VERIFIED = "DISCONNECTED_VERIFIED"
CAPTURE_UNKNOWN = "UNKNOWN"
CAPTURE_NOT_CONFIGURED = "NOT_CONFIGURED"

# Replay operation states. An unresolved state blocks a new ordinary motion.
OP_SUBMITTING = "SUBMITTING"
OP_RUNNING = "RUNNING"
OP_COMPLETED = "COMPLETED"
OP_REJECTED = "REJECTED"
OP_ABORTED = "ABORTED"
OP_TIMEOUT = "TIMEOUT"
OP_OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"
UNRESOLVED_STATES = {OP_SUBMITTING, OP_RUNNING, OP_OUTCOME_UNKNOWN}
RECOVERY_RESOLUTIONS = {
    "NO_MOTION_OBSERVED",
    "MOTION_VERIFIED",
    "UNKNOWN_ACCEPTED",
}
RELEASABLE_STATES = {
    OP_COMPLETED,
    OP_REJECTED,
    OP_ABORTED,
    OP_TIMEOUT,
    *(f"RESOLVED_{resolution}" for resolution in RECOVERY_RESOLUTIONS),
}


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
    def _piper_client(self, *, timeout_s: float | None = None) -> PiperReplayClient:
        if not self.settings.piper_replay_enabled:
            raise ServiceError(
                "PIPER_REPLAY_DISABLED",
                "the PiPER replay surface is not enabled; set "
                "ARMPI_PIPER_REPLAY=1 with ARMPI_GATEWAY_V1_URL/TOKEN",
                status_code=409,
            )
        url = self.settings.gateway_v1_url
        if not url:
            raise ServiceError(
                "PIPER_REPLAY_DISABLED",
                "ARMPI_GATEWAY_V1_URL is not configured",
                status_code=409,
            )
        if timeout_s is not None:
            # A short-lived client for bounded read probes; don't reuse the
            # execute-timeout client for status/health reads.
            try:
                return PiperReplayClient(
                    url,
                    token=self.settings.gateway_v1_token,
                    timeout_s=timeout_s,
                    expected_contract_hash=(
                        self.settings.gateway_v1_contract_hash
                        or EXPECTED_CONTRACT_HASH
                    ),
                )
            except ValueError as exc:
                raise ServiceError(
                    "PIPER_REPLAY_CONFIG", str(exc), status_code=409
                ) from exc
        client = getattr(self, "_piper_replay_client", None)
        if client is None:
            try:
                client = PiperReplayClient(
                    url,
                    token=self.settings.gateway_v1_token,
                    timeout_s=self.settings.piper_replay_timeout_s,
                    expected_contract_hash=(
                        self.settings.gateway_v1_contract_hash
                        or EXPECTED_CONTRACT_HASH
                    ),
                )
            except ValueError as exc:
                raise ServiceError(
                    "PIPER_REPLAY_CONFIG", str(exc), status_code=409
                ) from exc
            self._piper_replay_client = client
        return client

    @staticmethod
    def _piper_error(exc: PiperReplayError) -> ServiceError:
        if exc.code == "CONTRACT_MISMATCH":
            return ServiceError(
                "PIPER_CONTRACT_MISMATCH",
                str(exc),
                status_code=409,
                details={"error": exc.to_public_dict()},
            )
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

    @staticmethod
    def _assert_command_contract(command: dict[str, Any]) -> None:
        """Refuse a command that is not exactly the published schema shape.

        This is deliberately before any lease or dispatch. The Studio does not
        fill in velocities/accelerations or drop fields to make the command
        pass; those are contract decisions outside this repository.
        """
        try:
            errors = validate_motion_command(command)
        except ContractSchemaError as exc:
            raise ServiceError(
                "REPLAY_CONTRACT_UNAVAILABLE",
                "the pinned contract schema is unavailable; replay is refused",
                status_code=503,
                details={"schema_hash": SCHEMA_SHA256, "error": str(exc)},
            ) from exc
        if errors:
            raise ServiceError(
                "REPLAY_CONTRACT_INVALID",
                "the replay command does not validate against "
                "jcheng-interfaces v0.9.0; execution is refused",
                status_code=409,
                details={
                    "schema_hash": SCHEMA_SHA256,
                    "source": SCHEMA_SOURCE,
                    "errors": errors,
                },
            )

    def _record_piper(
        self,
        kind: str,
        status: str,
        details: dict[str, Any],
        error: str | None = None,
    ) -> bool:
        """Append one replay audit event; return False when storage failed.

        Callers that are about to produce a side effect must treat False as a
        hard failure. Post-result callers keep the real result and mark the
        audit incomplete instead of pretending the action did not happen.
        """
        try:
            self._append(
                self._event(kind, self._device_command_id(details), "api", status, error, details)
            )
            return True
        except ServiceError as exc:
            LOGGER.error("replay audit write failed for %s: %s", kind, exc.code)
            return False

    def _device_command_id(self, details: dict[str, Any]) -> str:
        operation_id = str(details.get("operation_id") or "").strip()
        if operation_id:
            return operation_id[:64]
        return "piper-replay"[:64]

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

    def _hold_piper_lease(
        self, lease: dict[str, Any], holder: str, operation_id: str
    ) -> None:
        """Record that an unknown outcome keeps its Studio-requested lease.

        The lease is not released while the system may still be executing:
        the executor's per-frame lease gate would abort the motion and take
        the no-feedback quick-stop path. The lease expires by its own TTL. A
        later release is an explicit, operator-scoped action, never an
        implicit cleanup before the next execute.
        """
        lease_id = str(lease.get("lease_id", ""))
        if not lease_id:
            return
        self._record_piper(
            "PIPER_REPLAY_LEASE_HELD",
            "held",
            {"lease_id": lease_id, "holder": holder, "operation_id": operation_id},
            "INTENT_OUTCOME_UNKNOWN",
        )

    def _release_operation_lease(
        self, client: PiperReplayClient, operation: dict[str, Any]
    ) -> dict[str, Any]:
        """Explicitly release one operation's lease and record the truth.

        Only a response with ``released=true`` removes the pending state. A
        False result, a timeout or a malformed response keeps the record.
        """
        lease_id = str(operation.get("lease_id") or "")
        holder = str(operation.get("holder") or "")
        if not lease_id:
            return {"released": False, "reason": "NO_LEASE"}
        try:
            released = client.release_lease(lease_id, holder=holder)
        except PiperReplayError as exc:
            self._record_piper(
                "PIPER_REPLAY_LEASE_RELEASE",
                "failed",
                {
                    "lease_id": lease_id,
                    "holder": holder,
                    "operation_id": operation.get("operation_id"),
                    "error": exc.to_public_dict(),
                },
                "LEASE_RELEASE_FAILED",
            )
            return {
                "released": False,
                "reason": "RELEASE_FAILED",
                "error": exc.to_public_dict(),
            }
        if not released:
            self._record_piper(
                "PIPER_REPLAY_LEASE_RELEASE",
                "not_released",
                {
                    "lease_id": lease_id,
                    "holder": holder,
                    "operation_id": operation.get("operation_id"),
                },
                "LEASE_NOT_RELEASED",
            )
            return {"released": False, "reason": "NOT_RELEASED"}
        self._record_piper(
            "PIPER_REPLAY_LEASE_RELEASE",
            "released",
            {
                "lease_id": lease_id,
                "holder": holder,
                "operation_id": operation.get("operation_id"),
            },
        )
        return {"released": True, "reason": "RELEASED"}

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

    def _preview_lock(self) -> threading.RLock:
        return self._piper_preview_lock

    def _execute_lock(self) -> threading.Lock:
        """One replay dispatch per console; concurrent executes are refused.

        Two different preflight tokens can describe overlapping motions. The
        gateway would serialize them, but the second would start from a stale
        pose decision. The Studio therefore admits one dispatch at a time and
        returns REPLAY_BUSY for a concurrent attempt. The lock is created in
        RobotService.__init__ so every startup path has the same lock.
        """
        return self._piper_execute_lock

    def _operation_lock(self) -> threading.RLock:
        """Serialize operation state transitions within this process."""
        return self._piper_operation_lock

    def _prune_previews(self) -> None:
        previews = self._previews()
        # TTL uses the monotonic clock so a wall-clock jump (NTP step, manual
        # change) can neither extend nor prematurely expire a preview. The
        # ISO expires_at is display-only. A record without a monotonic expiry
        # is treated as expired, never as immortal.
        monotonic_now = time.monotonic()
        for token, item in list(previews.items()):
            if float(item.get("expires_monotonic", 0.0)) <= monotonic_now:
                previews.pop(token, None)
        if len(previews) > MAX_PREVIEWS:
            ordered = sorted(
                previews.items(), key=lambda pair: pair[1].get("created_at", 0.0)
            )
            for token, _ in ordered[: len(previews) - MAX_PREVIEWS]:
                previews.pop(token, None)

    def _consumed_previews(self) -> dict[str, dict[str, Any]]:
        consumed = getattr(self, "_piper_consumed_previews", None)
        if consumed is None:
            consumed = {}
            self._piper_consumed_previews = consumed
        return consumed

    @staticmethod
    def _preview_hash(token: str) -> str:
        return "sha256:" + hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _remember_consumed(
        self, token_hash: str, operation_id: str, now: float
    ) -> None:
        consumed = self._consumed_previews()
        for key, item in list(consumed.items()):
            if float(item.get("expires_at", 0.0)) <= now:
                consumed.pop(key, None)
        consumed[token_hash] = {
            "operation_id": operation_id,
            "expires_at": now + 3600.0,
        }
        if len(consumed) > MAX_CONSUMED_PREVIEWS:
            ordered = sorted(
                consumed.items(), key=lambda pair: pair[1].get("expires_at", 0.0)
            )
            for key, _ in ordered[: len(consumed) - MAX_CONSUMED_PREVIEWS]:
                consumed.pop(key, None)

    def _remembered_operation(self, token_hash: str) -> str | None:
        now = time.monotonic()
        consumed = self._consumed_previews()
        item = consumed.get(token_hash)
        if item is None:
            return None
        if float(item.get("expires_at", 0.0)) <= now:
            consumed.pop(token_hash, None)
            return None
        return str(item.get("operation_id") or "") or None

    # ------------------------------------------------------------ capture guard
    def _capture_observation(self) -> dict[str, Any]:
        """Observe the capture service without collapsing errors into False.

        CONNECTED and UNKNOWN both refuse a new replay. Only a recent valid
        response that explicitly reports ``connected=false`` is
        DISCONNECTED_VERIFIED. NOT_CONFIGURED means the Studio has no capture
        client; it is not proof that no other process owns the hardware.
        """
        client = getattr(self, "capture", None)
        now = time.monotonic()
        last = getattr(self, "_capture_last_valid", None)
        last_at = last["at"] if last else None
        last_iso = last["iso"] if last else None
        age_s = None if last_at is None else round(now - last_at, 3)
        if client is None:
            return {
                "state": CAPTURE_NOT_CONFIGURED,
                "connected": None,
                "mode": None,
                "observed_at": None,
                "last_valid_at": last_iso,
                "age_s": age_s,
                "error": None,
            }
        try:
            status = client.status()
        except (CaptureWebError, OSError, ValueError) as exc:
            return {
                "state": CAPTURE_UNKNOWN,
                "connected": None,
                "mode": None,
                "observed_at": None,
                "last_valid_at": last_iso,
                "age_s": age_s,
                "error": {
                    "code": "CAPTURE_STATUS_UNKNOWN",
                    "message": str(exc),
                },
            }
        if not isinstance(status, dict) or not isinstance(
            status.get("connected"), bool
        ):
            return {
                "state": CAPTURE_UNKNOWN,
                "connected": None,
                "mode": None,
                "observed_at": None,
                "last_valid_at": last_iso,
                "age_s": age_s,
                "error": {
                    "code": "CAPTURE_INVALID_PAYLOAD",
                    "message": "capture status is missing a boolean 'connected'",
                },
            }
        iso = datetime.now(timezone.utc).isoformat()
        self._capture_last_valid = {"at": now, "iso": iso, "connected": status["connected"]}
        return {
            "state": (
                CAPTURE_CONNECTED
                if status["connected"]
                else CAPTURE_DISCONNECTED_VERIFIED
            ),
            "connected": bool(status["connected"]),
            "mode": status.get("mode") if isinstance(status.get("mode"), str) else None,
            "observed_at": iso,
            "last_valid_at": iso,
            "age_s": 0.0,
            "error": None,
        }

    def _capture_admission(
        self, observation: dict[str, Any]
    ) -> tuple[bool, str | None, str]:
        """Only a verified disconnection (or an explicit sole-writer
        attestation for an unconfigured service) may pass.

        Absence is not ownership: ``NOT_CONFIGURED`` means only that the
        Studio has no capture client. It passes only when the deployment has
        chosen ``attested_sole_writer`` and recorded a non-empty attestation
        naming the verified single-writer arrangement. Any unrecognized state
        fails closed as UNKNOWN.
        """
        state = observation.get("state")
        if state == CAPTURE_DISCONNECTED_VERIFIED:
            return True, None, ""
        if state == CAPTURE_CONNECTED:
            return (
                False,
                "REPLAY_CAPTURE_CONNECTED",
                "the capture service is connected and owns the same arm; "
                "stop or disconnect it before a replay",
            )
        if state == CAPTURE_NOT_CONFIGURED:
            if (
                self.settings.capture_absence_policy == "attested_sole_writer"
                and (self.settings.capture_absence_attestation or "").strip()
            ):
                return True, None, ""
            return (
                False,
                "REPLAY_CAPTURE_UNCONFIGURED",
                "no capture service is configured; absence is not proof that no "
                "other process owns the arm. Configure the capture service, or "
                "set JCHENG_CAPTURE_ABSENCE_POLICY=attested_sole_writer with a "
                "written sole-writer attestation for this deployment.",
            )
        return (
            False,
            "REPLAY_CAPTURE_UNKNOWN",
            "the capture service state is unknown or unrecognized; a new "
            "replay is refused",
        )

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
            if path.stat().st_size > MAX_TRAJECTORY_DOCUMENT_BYTES:
                raise TrajectoryDocumentError(
                    f"trajectory document exceeds {MAX_TRAJECTORY_DOCUMENT_BYTES} bytes"
                )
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
        data = (
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode("utf-8")
        path = self._trajectory_dir() / f"{normalized['id']}.json"
        if len(data) > MAX_TRAJECTORY_DOCUMENT_BYTES:
            raise ServiceError(
                "REPLAY_INVALID",
                "trajectory document is too large",
                status_code=413,
            )
        # Atomic uniqueness: two concurrent imports of the same id cannot
        # overwrite each other. O_EXCL is the authority, not a prior is_file().
        try:
            fd = os.open(
                path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
            )
        except FileExistsError as exc:
            raise ServiceError(
                "REPLAY_EXISTS",
                f"trajectory {normalized['id']!r} already exists; use a new id",
                status_code=409,
            ) from exc
        except OSError as exc:
            raise ServiceError(
                "REPLAY_STORE_WRITE_FAILED",
                f"could not create the trajectory file: {exc}",
                status_code=503,
            ) from exc
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            # Do not leave a partial trajectory behind under the claimed id.
            try:
                path.unlink()
            except OSError:
                pass
            raise ServiceError(
                "REPLAY_STORE_WRITE_FAILED",
                f"could not write the trajectory file: {exc}",
                status_code=503,
            ) from exc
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
    @staticmethod
    def _iso_age_s(value: Any) -> float | None:
        if not isinstance(value, str) or not value:
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return round(
            (datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds(),
            3,
        )

    def _unresolved_operations(
        self,
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        try:
            items = self.store.unresolved_piper_operations(self.settings.device_id)
        except StorageError as exc:
            return None, str(exc)
        # A healthy read clears a previous replay-store error; the base event
        # store keeps its own separate latch (self._storage_error).
        if getattr(self, "_piper_storage_error", None):
            self._piper_storage_error = None
        return items, None

    def _admission(
        self,
        *,
        state: dict[str, Any],
        safety: dict[str, Any],
        capture: dict[str, Any],
        health_status: Any,
        unresolved: list[dict[str, Any]] | None,
        store_error: str | None,
    ) -> tuple[bool, list[dict[str, str]]]:
        reasons: list[dict[str, str]] = []

        def block(code: str, message: str) -> None:
            reasons.append({"code": code, "message": message})

        if state.get("fresh") is not True:
            block("TELEMETRY_STALE", "the gateway measured state is not fresh")
        if health_status != "ok":
            block(
                "HEALTH_NOT_OK",
                f"gateway health is {health_status!r}; new motion is refused",
            )
        safety_state = safety.get("state")
        if safety_state == "STOP_LATCHED":
            block("STOP_LATCHED", "the system stop is latched")
        elif safety_state == "FAULT":
            block("SAFETY_FAULT", "the system reports a safety fault")
        elif safety_state == "MOTION_ACTIVE":
            block("MOTION_ACTIVE", "a system motion is already active")
        elif safety_state == "DISARMED":
            block("SAFETY_DISARMED", "the system is disarmed")
        elif safety_state != "ARMED_IDLE":
            block(
                "SAFETY_STATE_UNKNOWN",
                f"the safety state {safety_state!r} is not explicitly admissible",
            )
        if safety.get("stop_latched") is not False:
            block("STOP_LATCHED", "stop_latched is not explicitly false")
        capture_ok, capture_code, capture_message = self._capture_admission(capture)
        if not capture_ok and capture_code:
            block(capture_code, capture_message)
        if store_error is not None:
            block(
                "OPERATION_STORE_UNAVAILABLE",
                "the Studio cannot read its operation store; new motion is refused",
            )
        elif getattr(self, "_piper_storage_error", None) or getattr(
            self, "_storage_error", None
        ):
            block(
                "OPERATION_STORE_UNAVAILABLE",
                "an audit or operation write failed earlier; new motion is "
                "refused until the store is healthy and the operation is recovered",
            )
        elif unresolved:
            block(
                "RECOVERY_REQUIRED",
                "an earlier replay outcome is unresolved; inspect it and record recovery",
            )
        return not reasons, reasons

    def piper_replay_status(self) -> dict[str, Any]:
        capture = self._capture_observation()
        unresolved, store_error = self._unresolved_operations()
        base = {
            "enabled": self.settings.piper_replay_enabled,
            "configured": bool(self.settings.gateway_v1_url),
            "reachable": False,
            "authenticated": False,
            "contract_compatible": False,
            "telemetry_fresh": False,
            "motion_admissible": False,
            "ready": False,
            "capture_state": capture["state"],
            "capture_connected": capture["state"] == CAPTURE_CONNECTED,
            "capture_mode": capture.get("mode"),
            "capture_last_valid_at": capture.get("last_valid_at"),
            "capture_state_age_s": capture.get("age_s"),
            "capture_error": capture.get("error"),
            "capture_absence_policy": self.settings.capture_absence_policy,
            "capture_absence_attested": bool(
                self.settings.capture_absence_policy == "attested_sole_writer"
                and (self.settings.capture_absence_attestation or "").strip()
            ),
            "operations_unresolved": unresolved or [],
            "operations_store_error": store_error,
            "storage_error": (
                getattr(self, "_piper_storage_error", None)
                or getattr(self, "_storage_error", None)
            ),
        }
        if not self.settings.piper_replay_enabled:
            return {
                **base,
                "blocking_reasons": [
                    {
                        "code": "PIPER_REPLAY_DISABLED",
                        "message": "set ARMPI_PIPER_REPLAY=1 to enable the replay surface",
                    }
                ],
                "error": {
                    "code": "PIPER_REPLAY_DISABLED",
                    "message": "set ARMPI_PIPER_REPLAY=1 to enable the replay surface",
                },
            }
        try:
            client = self._piper_client(timeout_s=STATUS_PROBE_TIMEOUT_S)
            contract_payload = client.contract()
            contract = contract_payload.get("contract", {})
            state = client.state()
            safety = client.safety()
            health = client.health()
        except PiperReplayError as exc:
            compatible = exc.code == "CONTRACT_MISMATCH"
            if compatible:
                reasons = [
                    {
                        "code": "CONTRACT_MISMATCH",
                        "message": "the deployed gateway contract is not the "
                        "expected interface identity",
                    }
                ]
            else:
                reasons = [
                    {
                        "code": "GATEWAY_UNREACHABLE",
                        "message": "the replay gateway is not reachable or "
                        "returned an invalid payload",
                    }
                ]
            return {
                **base,
                "reachable": compatible,
                "authenticated": compatible,
                "blocking_reasons": reasons,
                "error": exc.to_public_dict(),
            }
        except ServiceError as exc:
            return {
                **base,
                "blocking_reasons": [{"code": exc.code, "message": exc.message}],
                "error": {"code": exc.code, "message": exc.message},
            }
        admissible, reasons = self._admission(
            state=state,
            safety=safety,
            capture=capture,
            health_status=health.get("status"),
            unresolved=unresolved,
            store_error=store_error,
        )
        return {
            **base,
            "reachable": True,
            "authenticated": True,
            "contract_compatible": True,
            "telemetry_fresh": state.get("fresh") is True,
            "motion_admissible": admissible,
            "ready": admissible,
            "blocking_reasons": reasons,
            "health_status": health.get("status"),
            "contract": contract,
            "contract_hash": contract.get("contract_hash"),
            "profile_hash": contract_payload.get("profile_hash"),
            "state": state,
            "state_age_s": self._iso_age_s(
                (state.get("header") or {}).get("stamp")
                if isinstance(state.get("header"), dict)
                else None
            ),
            "safety": safety,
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
        profile_hash = ""
        acquired: dict[str, Any] | None = None
        auto_lease = explicit_lease is None
        try:
            # Contract identity is a read-only GET. Shape validation must be
            # purely local and must happen before any lease write: an invalid
            # command must never POST /v1/leases or DELETE /v1/leases/{id}.
            contract_payload = client.contract()
            contract = contract_payload["contract"]
            profile_hash = str(contract_payload.get("profile_hash") or "")
            if explicit_lease is not None:
                lease_id, holder = explicit_lease
            else:
                holder = self._lease_holder()
            intent_id = f"intent-{secrets.token_hex(6)}"
            idempotency_key = f"idem-{secrets.token_hex(8)}"
            shape_command = trajectory_command(
                contract=contract,
                trajectory=trajectory,
                # The schema only requires a non-empty lease id; a placeholder
                # lets the shape be checked before the Studio requests one.
                lease_id=lease_id or "pending-lease",
                holder=holder,
                source="jcheng-studio:piper-replay",
                intent_id=intent_id,
                idempotency_key=idempotency_key,
                profile_hash=profile_hash,
            )
            self._assert_command_contract(shape_command)
            if explicit_lease is None:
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
                    intent_id=intent_id,
                    idempotency_key=idempotency_key,
                    profile_hash=profile_hash,
                )
                # Re-check the final command with the real lease id.
                self._assert_command_contract(command)
            else:
                command = shape_command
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
        now = time.monotonic()
        expires_at = time.time() + PREVIEW_TTL_S
        with self._preview_lock():
            self._prune_previews()
            self._previews()[token] = {
                "device_id": self.settings.device_id,
                "trajectory_id": trajectory_id,
                "points_sha256": trajectory.get("points_sha256"),
                "contract_hash": contract.get("contract_hash"),
                "profile_hash": profile_hash,
                # An auto lease is released right after the preview, so it is
                # not bound to the preview; execute requests a fresh one.
                "lease_id": "" if auto_lease else lease_id,
                "holder": holder,
                "auto_lease": auto_lease,
                "created_at": now,
                "expires_monotonic": now + PREVIEW_TTL_S,
                "expires_at": expires_at,
            }
        return {
            "approved": True,
            "device_id": self.settings.device_id,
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
            "profile_hash": profile_hash,
            "lease": {"auto": auto_lease, "holder": holder},
        }

    # --------------------------------------------------------------- execute
    @staticmethod
    def _public_operation(operation: dict[str, Any]) -> dict[str, Any]:
        unresolved = operation.get("state") in UNRESOLVED_STATES
        return {
            "operation_id": operation.get("operation_id"),
            "device_id": operation.get("device_id"),
            "trajectory_id": operation.get("trajectory_id"),
            "points_sha256": operation.get("points_sha256"),
            "contract_hash": operation.get("contract_hash"),
            "profile_hash": operation.get("profile_hash"),
            "state": operation.get("state"),
            "unresolved": unresolved,
            "reason_code": operation.get("reason_code"),
            "message": operation.get("message"),
            "result": operation.get("result"),
            "recovery": operation.get("recovery") or {},
            "has_lease": bool(operation.get("lease_id")),
            "created_at": operation.get("created_at"),
            "updated_at": operation.get("updated_at"),
        }

    def _find_operation_by_preview(self, token_hash: str) -> dict[str, Any] | None:
        try:
            return self.store.find_piper_operation_by_preview(token_hash)
        except StorageError as exc:
            self._piper_storage_error = str(exc)
            raise ServiceError(
                "STORAGE_WRITE_FAILED",
                "the operation store is unavailable; replay is refused",
                status_code=503,
                details={"storage_error": str(exc)},
            ) from exc

    def _duplicate_response(self, operation: dict[str, Any]) -> dict[str, Any]:
        payload = self._public_operation(operation)
        return {
            "duplicate": True,
            "operation_id": payload["operation_id"],
            "trajectory_id": payload["trajectory_id"],
            "points_sha256": payload["points_sha256"],
            "state": payload["state"],
            "unresolved": payload["unresolved"],
            "result": payload["result"],
            "message": (
                "this preview token already produced an operation; the Studio "
                "did not dispatch it again"
            ),
            "lease": {
                "auto": bool(operation.get("lease_auto")),
                "holder": operation.get("holder") or "",
            },
        }

    def piper_replay_operations(self, limit: int = 50) -> dict[str, Any]:
        try:
            items = self.store.list_piper_operations(limit)
        except StorageError as exc:
            raise ServiceError(
                "STORAGE_WRITE_FAILED",
                "operation store read failed",
                status_code=503,
                details={"storage_error": str(exc)},
            ) from exc
        public = [self._public_operation(item) for item in items]
        return {
            "items": public,
            "count": len(public),
            "unresolved_count": sum(1 for item in public if item["unresolved"]),
        }

    def piper_replay_recover(
        self,
        operation_id: str,
        *,
        operator: str,
        note: str,
        evidence: str,
        resolution: str,
    ) -> dict[str, Any]:
        """Record an operator-verified recovery for one unknown operation.

        This never changes the System safety state, never declares a physical
        result by itself, and never releases a lease automatically.
        """
        if len(operation_id) > 64 or not operation_id.strip():
            raise ServiceError(
                "REPLAY_INVALID", "invalid operation id", status_code=400
            )
        operator = operator.strip()
        note = note.strip()
        evidence = evidence.strip()
        if not operator or len(operator) > 128:
            raise ServiceError(
                "REPLAY_INVALID",
                "operator must be 1..128 characters",
                status_code=400,
            )
        if not note or len(note) > 1000:
            raise ServiceError(
                "REPLAY_INVALID", "note must be 1..1000 characters", status_code=400
            )
        if not evidence or len(evidence) > 500:
            raise ServiceError(
                "REPLAY_INVALID",
                "evidence must be 1..500 characters",
                status_code=400,
            )
        if resolution not in RECOVERY_RESOLUTIONS:
            raise ServiceError(
                "REPLAY_INVALID",
                f"resolution must be one of {sorted(RECOVERY_RESOLUTIONS)}",
                status_code=400,
            )
        with self._operation_lock():
            operation = self.store.get_piper_operation(operation_id)
            if operation is None:
                raise ServiceError(
                    "REPLAY_NOT_FOUND",
                    f"operation {operation_id!r} does not exist",
                    status_code=404,
                )
            if operation.get("device_id") != self.settings.device_id:
                raise ServiceError(
                    "REPLAY_WRONG_DEVICE",
                    "the operation belongs to another device console",
                    status_code=409,
                    details={"device_id": operation.get("device_id")},
                )
            current_state = operation.get("state")
            if current_state in {OP_SUBMITTING, OP_RUNNING}:
                raise ServiceError(
                    "REPLAY_OPERATION_ACTIVE",
                    f"operation state is {current_state}; an active dispatch "
                    "cannot be recovered",
                    status_code=409,
                    details={"operation_id": operation_id, "state": current_state},
                )
            if current_state != OP_OUTCOME_UNKNOWN:
                raise ServiceError(
                    "REPLAY_OPERATION_NOT_UNRESOLVED",
                    f"operation state is {current_state}; nothing to recover",
                    status_code=409,
                    details={"operation_id": operation_id, "state": current_state},
                )
            recovery = {
                "operator": operator,
                "note": note,
                "evidence": evidence,
                "resolution": resolution,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            }
            state = f"RESOLVED_{resolution}"
            try:
                updated = self.store.cas_piper_operation(
                    operation_id,
                    expected_states=(OP_OUTCOME_UNKNOWN,),
                    state=state,
                    recovery=recovery,
                )
            except StorageError as exc:
                self._piper_storage_error = str(exc)
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "could not record the recovery",
                    status_code=503,
                    details={"storage_error": str(exc)},
                ) from exc
            if not updated:
                current = self.store.get_piper_operation(operation_id)
                raise ServiceError(
                    "REPLAY_OPERATION_CHANGED",
                    "the operation changed while the recovery was recorded; "
                    "re-read the operation before retrying",
                    status_code=409,
                    details={
                        "operation_id": operation_id,
                        "state": (current or {}).get("state"),
                    },
                )
        audit_ok = self._record_piper(
            "PIPER_REPLAY_RECOVERED",
            "recovered",
            {
                "operation_id": operation_id,
                "trajectory_id": operation.get("trajectory_id"),
                "resolution": resolution,
                "operator": operator,
                "evidence": evidence,
            },
            None,
        )
        refreshed = self.store.get_piper_operation(operation_id) or operation
        return {
            **self._public_operation(refreshed),
            "audit_incomplete": not audit_ok,
        }

    def piper_replay_release_lease(self, operation_id: str) -> dict[str, Any]:
        """Explicitly release a resolved operation's held lease."""
        if len(operation_id) > 64 or not operation_id.strip():
            raise ServiceError(
                "REPLAY_INVALID", "invalid operation id", status_code=400
            )
        operation = self.store.get_piper_operation(operation_id)
        if operation is None:
            raise ServiceError(
                "REPLAY_NOT_FOUND",
                f"operation {operation_id!r} does not exist",
                status_code=404,
            )
        with self._operation_lock():
            operation = self.store.get_piper_operation(operation_id)
            if operation is None:
                raise ServiceError(
                    "REPLAY_NOT_FOUND",
                    f"operation {operation_id!r} does not exist",
                    status_code=404,
                )
            if operation.get("device_id") != self.settings.device_id:
                raise ServiceError(
                    "REPLAY_WRONG_DEVICE",
                    "the operation belongs to another device console",
                    status_code=409,
                )
            current_state = str(operation.get("state"))
            if current_state in {OP_SUBMITTING, OP_RUNNING}:
                raise ServiceError(
                    "REPLAY_OPERATION_RUNNING",
                    "the operation is still running; do not release its lease",
                    status_code=409,
                    details={"operation_id": operation_id, "state": current_state},
                )
            if current_state == OP_OUTCOME_UNKNOWN:
                raise ServiceError(
                    "REPLAY_RECOVERY_REQUIRED",
                    "record the recovery before releasing the held lease",
                    status_code=409,
                    details={"operation_id": operation_id},
                )
            if current_state not in RELEASABLE_STATES:
                raise ServiceError(
                    "REPLAY_OPERATION_NOT_RELEASABLE",
                    f"operation state is {current_state}; its lease cannot be "
                    "released from this state",
                    status_code=409,
                    details={"operation_id": operation_id, "state": current_state},
                )
            if not operation.get("lease_id"):
                return {
                    "operation_id": operation_id,
                    "released": False,
                    "reason": "ALREADY_RELEASED",
                }
            client = self._piper_client()
            outcome = self._release_operation_lease(client, operation)
            recovery = dict(operation.get("recovery") or {})
            recovery["lease_release"] = outcome
            try:
                updated = self.store.cas_piper_operation(
                    operation_id,
                    expected_states=(current_state,),
                    state=current_state,
                    clear_lease=bool(outcome.get("released")),
                    recovery=recovery,
                )
            except StorageError as exc:
                self._piper_storage_error = str(exc)
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "the lease result could not be recorded",
                    status_code=503,
                    details={"storage_error": str(exc)},
                ) from exc
            if not updated:
                current = self.store.get_piper_operation(operation_id)
                return {
                    "operation_id": operation_id,
                    **outcome,
                    "state_conflict": True,
                    "current_state": (current or {}).get("state"),
                }
            return {"operation_id": operation_id, **outcome}

    def _admission_error(
        self, reasons: list[dict[str, str]]
    ) -> ServiceError:
        code = reasons[0]["code"] if reasons else "REPLAY_NOT_ADMISSIBLE"
        mapping = {
            "RECOVERY_REQUIRED": "REPLAY_RECOVERY_REQUIRED",
            "REPLAY_CAPTURE_CONNECTED": "REPLAY_CAPTURE_CONNECTED",
            "REPLAY_CAPTURE_UNKNOWN": "REPLAY_CAPTURE_UNKNOWN",
            "REPLAY_CAPTURE_UNCONFIGURED": "REPLAY_CAPTURE_UNCONFIGURED",
            "STOP_LATCHED": "REPLAY_STOP_LATCHED",
            "SAFETY_DISARMED": "REPLAY_NOT_ADMISSIBLE",
            "SAFETY_FAULT": "REPLAY_NOT_ADMISSIBLE",
            "MOTION_ACTIVE": "REPLAY_NOT_ADMISSIBLE",
            "SAFETY_STATE_UNKNOWN": "REPLAY_NOT_ADMISSIBLE",
            "TELEMETRY_STALE": "REPLAY_NOT_ADMISSIBLE",
            "HEALTH_NOT_OK": "REPLAY_NOT_ADMISSIBLE",
            "OPERATION_STORE_UNAVAILABLE": "REPLAY_STORAGE_UNAVAILABLE",
            "CONTRACT_MISMATCH": "PIPER_GATEWAY_ERROR",
        }
        public = mapping.get(code, "REPLAY_NOT_ADMISSIBLE")
        message = (
            reasons[0]["message"] if reasons else "the replay is not admissible"
        )
        return ServiceError(
            public,
            message,
            status_code=503 if public == "REPLAY_STORAGE_UNAVAILABLE" else 409,
            details={"blocking_reasons": reasons},
        )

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
        token_hash = self._preview_hash(preview_token)

        # A retry, a double click or a refresh after a lost response must not
        # dispatch again. The operation store is checked before the in-memory
        # preview map, so a restart keeps the same guarantee.
        remembered = self._remembered_operation(token_hash)
        if remembered:
            operation = self.store.get_piper_operation(remembered)
            if operation is not None:
                return self._duplicate_response(operation)
        existing = self._find_operation_by_preview(token_hash)
        if existing is not None:
            self._remember_consumed(token_hash, str(existing["operation_id"]), time.monotonic())
            return self._duplicate_response(existing)

        # Read the preview without consuming it: a typo in the confirmation
        # phrase or a transient admission refusal must not burn the token that
        # required a full validate call. It is consumed only when the operation
        # is recorded below.
        with self._preview_lock():
            preview = self._previews().get(preview_token)
            expired = False
            if preview is not None and float(
                preview.get("expires_monotonic", 0.0)
            ) <= time.monotonic():
                self._previews().pop(preview_token, None)
                preview = None
                expired = True
        if preview is None:
            raise ServiceError(
                "REPLAY_PREVIEW_EXPIRED" if expired else "REPLAY_PREVIEW_REQUIRED",
                "the preview token expired; validate again"
                if expired
                else "validate the trajectory first; the preview token is missing or used",
                status_code=409,
            )
        if preview.get("device_id") != self.settings.device_id:
            raise ServiceError(
                "REPLAY_PREVIEW_MISMATCH",
                "the preview belongs to another device console; validate again",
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

        execute_lock = self._execute_lock()
        if not execute_lock.acquire(blocking=False):
            raise ServiceError(
                "REPLAY_BUSY",
                "another replay dispatch is in progress on this console; wait "
                "for its result before starting another",
                status_code=409,
            )
        try:
            client = self._piper_client()
            try:
                contract_payload = client.contract()
                contract = contract_payload["contract"]
                profile_hash = str(contract_payload.get("profile_hash") or "")
                state = client.state()
                safety = client.safety()
                health = client.health()
            except PiperReplayError as exc:
                raise self._piper_error(exc) from exc
            if (
                preview.get("contract_hash") != contract.get("contract_hash")
                or preview.get("profile_hash") != profile_hash
            ):
                raise ServiceError(
                    "REPLAY_PREVIEW_MISMATCH",
                    "the gateway contract/profile changed since the preview; "
                    "validate again",
                    status_code=409,
                )
            capture = self._capture_observation()
            unresolved, store_error = self._unresolved_operations()
            admissible, reasons = self._admission(
                state=state,
                safety=safety,
                capture=capture,
                health_status=health.get("status"),
                unresolved=unresolved,
                store_error=store_error,
            )
            if not admissible:
                raise self._admission_error(reasons)

            operation_id = f"op_{secrets.token_hex(8)}"
            intent_id = f"intent-{secrets.token_hex(6)}"
            idempotency_key = f"idem-{secrets.token_hex(8)}"
            created_at = datetime.now(timezone.utc).isoformat()
            # Refuse a non-contract command before persisting an operation or
            # acquiring a lease. A placeholder lease lets the shape be checked
            # when the Studio will request its own short-lived lease.
            shape_command = trajectory_command(
                contract=contract,
                trajectory=trajectory,
                lease_id=lease_id or "pending-lease",
                holder=holder,
                source="jcheng-studio:piper-replay",
                intent_id=intent_id,
                idempotency_key=idempotency_key,
                profile_hash=profile_hash,
            )
            self._assert_command_contract(shape_command)
            try:
                inserted = self.store.insert_piper_operation(
                    operation_id=operation_id,
                    device_id=self.settings.device_id,
                    trajectory_id=trajectory_id,
                    points_sha256=str(trajectory.get("points_sha256") or ""),
                    contract_hash=str(contract.get("contract_hash") or ""),
                    profile_hash=profile_hash,
                    intent_id=intent_id,
                    idempotency_key=idempotency_key,
                    preview_token_hash=token_hash,
                    lease_id=None if auto_lease else lease_id,
                    holder=holder,
                    lease_auto=auto_lease,
                    state=OP_SUBMITTING,
                    created_at=created_at,
                )
            except StorageError as exc:
                self._piper_storage_error = str(exc)
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "the operation could not be recorded; the replay was not sent",
                    status_code=503,
                    details={"storage_error": str(exc)},
                ) from exc
            if not inserted:
                existing = self._find_operation_by_preview(token_hash)
                if existing is not None:
                    self._remember_consumed(
                        token_hash, str(existing["operation_id"]), time.monotonic()
                    )
                    return self._duplicate_response(existing)
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "the operation was not inserted and no existing record was found",
                    status_code=503,
                )
            # The operation is durable: consume the preview now so it cannot
            # start a second dispatch, while every earlier refusal kept it
            # available for the operator to correct and retry.
            with self._preview_lock():
                previews = self._previews()
                if previews.get(preview_token) is preview:
                    previews.pop(preview_token, None)
            self._remember_consumed(token_hash, operation_id, time.monotonic())

            details = {
                "operation_id": operation_id,
                "trajectory_id": trajectory_id,
                "lease_id": lease_id,
                "holder": holder,
                "lease_auto": auto_lease,
                "points_sha256": trajectory.get("points_sha256"),
                "confirm": expected,
                "contract_hash": contract.get("contract_hash"),
                "profile_hash": profile_hash,
            }
            # The durable record exists; the audit event is the second required
            # write before a side effect. If it fails, abort without sending.
            if not self._record_piper("PIPER_REPLAY_SUBMIT", "submitting", details):
                try:
                    self.store.update_piper_operation(
                        operation_id,
                        state=OP_ABORTED,
                        reason_code="STORAGE_WRITE_FAILED",
                        message="the audit event could not be written; nothing was sent",
                    )
                except StorageError:
                    pass
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "the audit record could not be written; the replay was not sent",
                    status_code=503,
                )

            acquired: dict[str, Any] | None = None
            keep_lease = False
            dispatched = False
            try:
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
                        try:
                            self.store.update_piper_operation(
                                operation_id,
                                state=OP_ABORTED,
                                reason_code="LEASE_ACQUIRE_FAILED",
                                message=str(exc),
                            )
                        except StorageError:
                            pass
                        raise self._piper_error(exc) from exc
                    lease_id = str(acquired.get("lease_id", "")).strip()
                    if not lease_id:
                        raise PiperReplayError(
                            "gateway lease response carried no lease_id",
                            code="INVALID_PAYLOAD",
                        )
                    try:
                        self.store.update_piper_operation(
                            operation_id, state=OP_SUBMITTING, lease_id=lease_id
                        )
                    except StorageError as exc:
                        self._piper_storage_error = str(exc)
                        raise ServiceError(
                            "STORAGE_WRITE_FAILED",
                            "the lease could not be recorded; the replay was not sent",
                            status_code=503,
                        ) from exc

                try:
                    command = trajectory_command(
                        contract=contract,
                        trajectory=trajectory,
                        lease_id=lease_id,
                        holder=holder,
                        source="jcheng-studio:piper-replay",
                        intent_id=intent_id,
                        idempotency_key=idempotency_key,
                        profile_hash=profile_hash,
                    )
                    self._assert_command_contract(command)
                except ServiceError as exc:
                    try:
                        self.store.update_piper_operation(
                            operation_id,
                            state=OP_ABORTED,
                            reason_code=str(exc.code or "PRE_DISPATCH_FAILED"),
                            message=exc.message,
                        )
                    except StorageError:
                        pass
                    raise
                if acquired is not None:
                    # The preview's lease was released after the preview, so the
                    # fresh lease must pass the system pre-check before executing.
                    validation = client.validate(command)
                    if not validation.get("approved"):
                        self._record_piper(
                            "PIPER_REPLAY_VALIDATE",
                            "rejected",
                            details,
                            "INTENT_REJECTED",
                        )
                        try:
                            self.store.update_piper_operation(
                                operation_id,
                                state=OP_REJECTED,
                                reason_code=str(
                                    validation.get("reason_code") or "INTENT_REJECTED"
                                ),
                                message="the gateway rejected the replay at execute",
                            )
                        except StorageError:
                            pass
                        raise ServiceError(
                            "INTENT_REJECTED",
                            str(validation.get("reason_code") or "validation rejected"),
                            status_code=409,
                            details={"validation": validation, "operation_id": operation_id},
                        )
                try:
                    advanced = self.store.cas_piper_operation(
                        operation_id,
                        expected_states=(OP_SUBMITTING,),
                        state=OP_RUNNING,
                    )
                except StorageError as exc:
                    self._piper_storage_error = str(exc)
                    raise ServiceError(
                        "STORAGE_WRITE_FAILED",
                        "the operation state could not be advanced; nothing was sent",
                        status_code=503,
                    ) from exc
                if not advanced:
                    current = self.store.get_piper_operation(operation_id)
                    raise ServiceError(
                        "REPLAY_OPERATION_CHANGED",
                        "the operation changed before dispatch; nothing was sent",
                        status_code=409,
                        details={
                            "operation_id": operation_id,
                            "state": (current or {}).get("state"),
                        },
                    )
                dispatched = True
                result = client.execute(
                    command, idempotency_key=command["idempotency_key"]
                )
                # TIMEOUT/UNKNOWN outcomes are still potentially executing in
                # the system: keep the Studio-requested lease until its TTL
                # rather than releasing it mid-motion.
                if str(result.get("outcome")) not in {
                    "COMPLETED",
                    "REJECTED",
                    "ABORTED",
                }:
                    keep_lease = True
            except PiperReplayError as exc:
                if dispatched:
                    # The transport failed while the system may still be executing.
                    # Keep the lease and let the bounded motion finish.
                    keep_lease = True
                    unknown_ok = True
                    try:
                        unknown_ok = self.store.cas_piper_operation(
                            operation_id,
                            expected_states=(OP_RUNNING,),
                            state=OP_OUTCOME_UNKNOWN,
                            reason_code=str(exc.code or "INTENT_OUTCOME_UNKNOWN"),
                            message=str(exc),
                            lease_id=lease_id or None,
                        )
                    except StorageError as storage_exc:
                        unknown_ok = False
                        self._piper_storage_error = str(storage_exc)
                    audit_ok = self._record_piper(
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
                        details={
                            "operation_id": operation_id,
                            "error": exc.to_public_dict(),
                            "audit_incomplete": not (unknown_ok and audit_ok),
                        },
                    ) from exc
                # A pre-dispatch failure (lease, validate transport, command
                # build) sent nothing: release the lease and close the operation
                # as ABORTED so it cannot strand SUBMITTING.
                keep_lease = False
                try:
                    self.store.update_piper_operation(
                        operation_id,
                        state=OP_ABORTED,
                        reason_code=str(exc.code or "PRE_DISPATCH_FAILED"),
                        message=str(exc),
                    )
                except StorageError:
                    pass
                self._record_piper(
                    "PIPER_REPLAY_ABORTED",
                    "aborted",
                    {**details, "error": exc.to_public_dict()},
                    str(exc.code or "PRE_DISPATCH_FAILED"),
                )
                raise self._piper_error(exc) from exc
            finally:
                if acquired is not None:
                    if keep_lease:
                        self._hold_piper_lease(acquired, holder, operation_id)
                    else:
                        self._release_piper_lease(client, acquired, holder)

            outcome = str(result.get("outcome"))
            terminal = {
                "COMPLETED": OP_COMPLETED,
                "REJECTED": OP_REJECTED,
                "ABORTED": OP_ABORTED,
                "TIMEOUT": OP_OUTCOME_UNKNOWN,
                "UNKNOWN": OP_OUTCOME_UNKNOWN,
            }.get(outcome, OP_OUTCOME_UNKNOWN)
            update_ok = True
            state_conflict = False
            current_state: str | None = None
            try:
                update_ok = self.store.cas_piper_operation(
                    operation_id,
                    expected_states=(OP_RUNNING,),
                    state=terminal,
                    reason_code=str(result.get("reason_code") or "") or None,
                    message=str(result.get("message") or "") or None,
                    result=result,
                )
                if not update_ok:
                    state_conflict = True
                    current = self.store.get_piper_operation(operation_id)
                    current_state = (current or {}).get("state")
            except StorageError as exc:
                update_ok = False
                self._piper_storage_error = str(exc)
                LOGGER.error("could not persist operation %s result: %s", operation_id, exc)
            audit_ok = self._record_piper(
                "PIPER_REPLAY_EXECUTE",
                "completed" if outcome == "COMPLETED" else outcome.lower(),
                {**details, "result": result},
                None if outcome == "COMPLETED" else str(result.get("reason_code")),
            )
            return {
                "duplicate": False,
                "operation_id": operation_id,
                "state": terminal,
                "state_conflict": state_conflict,
                "current_state": current_state,
                "trajectory_id": trajectory_id,
                "points_sha256": trajectory.get("points_sha256"),
                "lease": {"auto": auto_lease, "holder": holder},
                "result": result,
                "audit_incomplete": not (update_ok and audit_ok),
            }
        finally:
            execute_lock.release()
