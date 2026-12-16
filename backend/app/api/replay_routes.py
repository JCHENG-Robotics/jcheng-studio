"""PiPER X replay routes (forward intent to the system gateway only)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from .deps import _service

replay_router = APIRouter()


class PiperReplayValidateIn(BaseModel):
    trajectory_id: str = Field(min_length=1, max_length=64)
    # Optional: when both are omitted the Studio requests a short-lived lease
    # from the system gateway for this call. Supplying one requires both.
    lease_id: str = Field(default="", max_length=128)
    holder: str = Field(default="", max_length=128)


class PiperReplayExecuteIn(PiperReplayValidateIn):
    preview_token: str = Field(min_length=16, max_length=128)
    confirm: str = Field(min_length=1, max_length=200)


class PiperOperationRecoverIn(BaseModel):
    operator: str = Field(min_length=1, max_length=128)
    note: str = Field(min_length=1, max_length=1000)
    evidence: str = Field(min_length=1, max_length=500)
    resolution: str = Field(min_length=1, max_length=64)


@replay_router.get("/piper/replay/status")
def piper_replay_status(request: Request) -> dict[str, Any]:
    """Gateway health, live state and safety for the replay surface."""
    return _service(request).piper_replay_status()


@replay_router.get("/piper/replay/trajectories")
def piper_replay_trajectories(request: Request) -> dict[str, Any]:
    """Registered replay trajectories from the system gateway."""
    return _service(request).piper_replay_trajectories()


@replay_router.get("/piper/replay/trajectories/{trajectory_id}")
def piper_replay_trajectory(trajectory_id: str, request: Request) -> dict[str, Any]:
    return _service(request).piper_replay_trajectory(trajectory_id)


@replay_router.post("/piper/replay/trajectories")
def piper_replay_import(body: dict[str, Any], request: Request) -> dict[str, Any]:
    """Import one Studio-local replay JSON (an exported episode or plan)."""
    return _service(request).piper_replay_import(body)


@replay_router.post("/piper/replay/smoke")
def piper_replay_smoke(request: Request) -> dict[str, Any]:
    """Create a measured-relative 4-waypoint smoke plan in the local store."""
    return _service(request).piper_replay_smoke()


@replay_router.post("/piper/replay/poses/{pose_id}/plan")
def piper_replay_pose_plan(pose_id: str, request: Request) -> dict[str, Any]:
    """Create a measured-to-registered-pose trajectory in the local store."""
    return _service(request).piper_replay_pose_plan(pose_id)


@replay_router.post("/piper/replay/validate")
def piper_replay_validate(
    body: PiperReplayValidateIn, request: Request
) -> dict[str, Any]:
    """Preview a replay: the system validates it against its runtime profile."""
    return _service(request).piper_replay_validate(
        trajectory_id=body.trajectory_id,
        lease_id=body.lease_id,
        holder=body.holder,
    )


@replay_router.post("/piper/replay/execute")
def piper_replay_execute(
    body: PiperReplayExecuteIn, request: Request
) -> dict[str, Any]:
    """Forward one supervised replay with the operator's lease."""
    return _service(request).piper_replay_execute(
        trajectory_id=body.trajectory_id,
        lease_id=body.lease_id,
        holder=body.holder,
        preview_token=body.preview_token,
        confirm=body.confirm,
    )


@replay_router.get("/piper/replay/operations")
def piper_replay_operations(
    request: Request, limit: int = Query(default=50, ge=1, le=200)
) -> dict[str, Any]:
    """Recent replay operations, including unresolved UNKNOWN outcomes."""
    return _service(request).piper_replay_operations(limit)


@replay_router.post("/piper/replay/operations/{operation_id}/recover")
def piper_replay_recover(
    operation_id: str, body: PiperOperationRecoverIn, request: Request
) -> dict[str, Any]:
    """Record an operator-verified recovery; never changes System safety."""
    return _service(request).piper_replay_recover(
        operation_id,
        operator=body.operator,
        note=body.note,
        evidence=body.evidence,
        resolution=body.resolution,
    )


@replay_router.post("/piper/replay/operations/{operation_id}/release-lease")
def piper_replay_release_lease(
    operation_id: str, request: Request
) -> dict[str, Any]:
    """Explicitly release the held lease of a resolved operation."""
    return _service(request).piper_replay_release_lease(operation_id)
