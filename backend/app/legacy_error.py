"""Compatibility error for retired legacy motion HTTP entry points."""
from __future__ import annotations
from .errors import ServiceError
LEGACY_MOTION_DISABLED = "LEGACY_MOTION_DISABLED"
def legacy_motion_error(operation: str) -> ServiceError:
    return ServiceError(
        LEGACY_MOTION_DISABLED,
        f"legacy motion entry point {operation} is retired",
        status_code=410,
        details={
            "operation": operation,
            "migration": "Use POST /api/session/intent/joint or /api/session/intent/gripper with a System-issued lease_id, and POST /api/teleop/stop for stop.",
            "retired": "legacy motion is retired and cannot be re-enabled",
            "policy": "docs/INTEGRATION.md#legacy-motion-retirement-t12-b",
        },
    )
