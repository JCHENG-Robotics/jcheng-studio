"""Pure PiPER replay policy helpers: identifiers, leases, contracts, errors.

Extracted from ``piper_replay_ops`` so the replay state machine and policy
constants live in separate modules. No function here touches the gateway or
the operation store.
"""

from __future__ import annotations

import math
from typing import Any

from ..adapters.piper_replay import PiperReplayError
from ..contract_schema import (
    ContractSchemaError,
    SCHEMA_SHA256,
    SCHEMA_SOURCE,
    validate_motion_command,
)
from ..errors import ServiceError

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


def piper_error(exc: PiperReplayError) -> ServiceError:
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


def assert_command_contract(command: dict[str, Any]) -> None:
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


def check_ids(trajectory_id: str, lease_id: str = "", holder: str = "") -> None:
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


def lease_pair(lease_id: str, holder: str) -> tuple[str, str] | None:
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


def lease_holder(settings: Any) -> str:
    holder = str(
        getattr(settings, "piper_replay_lease_holder", "") or ""
    ).strip()
    return holder or DEFAULT_LEASE_HOLDER


def execute_lease_window_ms(duration_s: float) -> tuple[int, int]:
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


def confirm_phrase(trajectory: dict[str, Any]) -> str:
    return (
        f"RUN {trajectory['id']} {trajectory['point_count']}wp "
        f"{trajectory['duration_s']:.1f}s"
    )
