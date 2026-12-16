"""Offline-only DexHand 021S command and lease model.

There is no device transport in this module. A native gateway can be added
after the installed S-T firmware, adapter and independent stop are qualified.
"""

from math import isclose
from threading import Lock
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Header, Request
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from .errors import ServiceError
from .safety.lease import LeaseConflict, LeaseManager

# Rotation (axis 4) follows the same 0..108 deg envelope as the real
# workstation service (tools/workstation/workstation_service.py).
ANGLE_LIMITS_DEG = (75, 75, 75, 108)
TTL_S = 12
Axis = Literal[1, 2, 3, 4]
Operation = Literal["connect", "heartbeat", "release", "stop", "position", "current-limit"]


class SimulatorCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    axis: Axis | None = None
    angle_deg: FiniteFloat | None = None
    current_limit_raw: Annotated[int, Field(strict=True, ge=0, le=65535)] | None = None


def _angle_units(axis: int, angle_deg: float) -> int:
    limit = ANGLE_LIMITS_DEG[axis - 1]
    value = angle_deg * 10
    encoded = round(value)
    if not (0 <= angle_deg <= limit and isclose(value, encoded, rel_tol=0, abs_tol=1e-8)):
        raise ServiceError(
            "DEXHAND_POSITION", f"轴 {axis} 的角度须为 0–{limit}°，步长 0.1°。", status_code=422
        )
    return encoded


def register_dexhand_sim(app: FastAPI) -> None:
    prefix = "/api/router/dexhand-sim"
    leases = LeaseManager()
    guard = Lock()
    angles = [0, 0, 0, 0]
    limits: list[int | None] = [None] * 4
    stopped = False

    def snapshot(session: str) -> dict:
        owner = leases.owner()
        return {
            "mode": "simulation",
            "stopped": stopped,
            "held_by_this_page": owner == session,
            "lease_active": owner is not None,
            "axes": [
                {"axis": index + 1, "angle_deg": value / 10,
                 "max_angle_deg": ANGLE_LIMITS_DEG[index], "current_limit_raw": limits[index]}
                for index, value in enumerate(angles)
            ],
        }

    Session = Annotated[UUID, Header(alias="X-Workstation-Session")]
    Lease = Annotated[str, Header(alias="X-Workstation-Lease")]

    @app.get(prefix + "/state")
    def state(session: Session):
        with guard:
            return snapshot(str(session))

    @app.post(prefix + "/{action}")
    def command(action: Operation, body: SimulatorCommand, request: Request, session: Session, lease: Lease = ""):
        if (request.url.hostname not in {"127.0.0.1", "localhost"}
                or request.headers.get("origin") != str(request.base_url).rstrip("/")):
            raise ServiceError("DEXHAND_ORIGIN", "请在本机 Studio 页面操作。", status_code=403)
        nonlocal stopped
        owner = str(session)
        with guard:
            if action == "stop":
                stopped = True
                leases.revoke()
                return snapshot(owner)
            if action == "connect":
                try:
                    acquired = leases.acquire(owner, TTL_S)
                except LeaseConflict as exc:
                    raise ServiceError("DEXHAND_LEASE", "另一页面持有离线租约。", status_code=409) from exc
                stopped = False
                return {**snapshot(owner), "lease_id": acquired.lease_id}
            if stopped or not leases.check(lease, owner).ok:
                raise ServiceError("DEXHAND_LEASE", "请先取得有效的离线租约。", status_code=409)
            if action == "release":
                leases.release(lease, owner)
            elif action == "heartbeat":
                if not leases.heartbeat(lease, owner).ok:
                    raise ServiceError("DEXHAND_LEASE", "离线租约已失效。", status_code=409)
            elif action == "position" and body.axis is not None and body.angle_deg is not None:
                angles[body.axis - 1] = _angle_units(body.axis, body.angle_deg)
            elif action == "current-limit" and body.axis is not None and body.current_limit_raw is not None:
                limits[body.axis - 1] = body.current_limit_raw
            else:
                raise ServiceError("DEXHAND_COMMAND", "缺少轴号、位置或电流上限。", status_code=422)
            return snapshot(owner)
