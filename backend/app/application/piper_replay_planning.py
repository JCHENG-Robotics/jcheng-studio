"""Measured-relative smoke plans and registered-pose plans.

Extracted from ``piper_replay_ops``. Both produce a Studio-local trajectory
document via ``piper_replay_import``; the system gateway still re-validates
every command at execute time.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from ..adapters.piper_replay import PiperReplayError
from ..errors import ServiceError
from .piper_trajectory import (
    ENVELOPE_TOLERANCE_DEG,
    FIRMWARE_ENVELOPE_DEG,
    JOINT_NAMES,
    MAX_DURATION_S,
    POSE_PLAN_MIN_DURATION_S,
    POSE_PLAN_SPEED_DEG_S,
)


class PiperReplayPlanningMixin:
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
