"""Replay admission policy, status view helpers and public projections.

Extracted from ``piper_replay_ops`` so the fail-closed admission rules and
HTTP error mapping are separate from transport orchestration.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from ..errors import ServiceError
from .piper_replay_policy import UNRESOLVED_STATES


def iso_age_s(value: Any) -> float | None:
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


def admission(
    *,
    state: dict[str, Any],
    safety: dict[str, Any],
    capture: dict[str, Any],
    health_status: Any,
    unresolved: list[dict[str, Any]] | None,
    store_error: str | None,
    storage_failed: bool,
    capture_admission: Callable[[dict[str, Any]], tuple[bool, str | None, str]],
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
    capture_ok, capture_code, capture_message = capture_admission(capture)
    if not capture_ok and capture_code:
        block(capture_code, capture_message)
    if store_error is not None:
        block(
            "OPERATION_STORE_UNAVAILABLE",
            "the Studio cannot read its operation store; new motion is refused",
        )
    elif storage_failed:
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


def admission_error(reasons: list[dict[str, str]]) -> ServiceError:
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
    message = reasons[0]["message"] if reasons else "the replay is not admissible"
    return ServiceError(
        public,
        message,
        status_code=503 if public == "REPLAY_STORAGE_UNAVAILABLE" else 409,
        details={"blocking_reasons": reasons},
    )


def public_operation(operation: dict[str, Any]) -> dict[str, Any]:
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
