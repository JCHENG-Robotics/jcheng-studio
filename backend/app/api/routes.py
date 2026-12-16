"""REST and WebSocket routes.

The API never exposes a serial port or arbitrary ROS call. It exposes named
business actions with structured validation results.
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import (
    APIRouter,
    Body,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field, StrictBool

from .. import __version__
from ..adapters.capture_targets import TARGETS
from ..adapters.capture_web import CaptureWebClient, CaptureWebError
from ..adapters.gateway_v1 import EXPECTED_CONTRACT_HASH
from ..auth import scope_authenticated
from ..domain.data_collection import DataCollectionError, load_inventory
from ..domain.models import MotionTarget
from ..domain.profile import ProfileParams
from ..errors import ServiceError
from ..legacy_error import legacy_motion_error
from ..service import RobotService
from ..system_intent import require_system_intent

from .capture_routes import capture_router
from .ckw_review import router as ckw_review_router
from .deps import _service
from .replay_routes import replay_router as piper_replay_router
from .session_routes import session_router

router = APIRouter(prefix="/api")
router.include_router(ckw_review_router)


def _ws_authorized(websocket: WebSocket) -> bool:
    """Header token or the HttpOnly session cookie; never a query token."""
    token = websocket.app.state.settings.api_token
    sessions = getattr(websocket.app.state, "auth_sessions", None)
    if not token:
        return True
    if sessions is None:
        return False
    return scope_authenticated(
        websocket.scope, token=token, sessions=sessions
    )


class TargetIn(BaseModel):
    joint: str = Field(min_length=1, max_length=64)
    target_rad: float
    duration_s: float


class ProfileIn(BaseModel):
    """The fast task path: one dense S-curve instead of a single point."""

    # Generous sanity bounds only; the takeover.yaml fast profile is the
    # authoritative limit and is checked by the service.
    vmax_rad_s: float = Field(gt=0, le=100.0)
    amax_rad_s2: float = Field(gt=0, le=1000.0)
    dt_s: float = Field(default=0.05, ge=0.025, le=0.5)


class PreviewIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    targets: list[TargetIn] = Field(min_length=1, max_length=12)
    profile: ProfileIn | None = None
    fast: bool = False


class ExecuteIn(PreviewIn):
    # Deliberately no min_length: an empty/whitespace system lease is a
    # semantic rejection (400 from MotionOperations), not a schema error, and
    # it must never reach dispatch.
    lease_id: str = Field(max_length=128)
    preview_token: str = Field(min_length=1, max_length=256)
    command_id: str = Field(min_length=1, max_length=128)
    idempotency_key: str | None = Field(default=None, max_length=256)


class LeaseIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    ttl_s: int | None = Field(default=None, ge=1, le=3600)


class HeartbeatIn(LeaseIn):
    lease_id: str = Field(min_length=1, max_length=128)


class ReleaseIn(BaseModel):
    lease_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)


class StopIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    lease_id: str | None = Field(default=None, max_length=128)
    command_id: str | None = Field(default=None, max_length=128)


class SystemStopIn(BaseModel):
    operator_id: str = Field(min_length=1, max_length=128)
    reason: str = Field(default="operator stop from the teleop panel", max_length=500)


class FaultIn(BaseModel):
    kind: str = Field(min_length=1, max_length=64)
    joint: str | None = Field(default=None, max_length=64)


class CameraReferenceIn(BaseModel):
    note: str = Field(default="", max_length=500)


def _require_legacy_motion(service: RobotService, operation: str) -> None:
    """Refuse a retired legacy motion entry point with HTTP 410 Gone.

    T12-B removed the local dispatch path: no environment switch re-enables
    these endpoints, and the migration hint points at the system intent path.
    """
    raise legacy_motion_error(operation)


_LEGACY_MOTION_ROUTES = {
    "/api/motion/execute": "POST /api/motion/execute",
    "/api/chassis/pulse": "POST /api/chassis/pulse",
    "/api/motion/stop": "POST /api/motion/stop",
}


def _legacy_motion_gate(request: Request) -> None:
    """Route dependency: answer 410 before the request body is validated.

    A deprecated endpoint must stay unmistakably unavailable even for a stale
    client with an old or partial payload, so this runs before the Pydantic
    body model.
    """
    operation = _LEGACY_MOTION_ROUTES.get(request.url.path)
    if operation is not None:
        _require_legacy_motion(_service(request), operation)


def _targets(items: list[TargetIn]) -> list[MotionTarget]:
    return [
        MotionTarget(joint=item.joint, target_rad=item.target_rad, duration_s=item.duration_s)
        for item in items
    ]


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    return _service(request).health()


@router.get("/build-info")
def build_info(request: Request) -> dict[str, Any]:
    """Non-sensitive build identity for detecting a front/back mismatch."""
    service = _service(request)
    settings = service.settings
    return {
        "product": "JCHENG Studio",
        "product_version": settings.studio_version,
        "api_version": settings.api_version,
        "schema_version": settings.schema_version,
        "backend_package_version": __version__,
        "studio_commit": settings.studio_commit or "unknown",
        "source": "source-checkout",
        "expected_contract_hash": settings.gateway_v1_contract_hash
        or EXPECTED_CONTRACT_HASH,
    }


@router.get("/state")
def state(request: Request) -> dict[str, Any]:
    return _service(request).get_state()


@router.get("/connection")
def connection(request: Request) -> dict[str, Any]:
    return _service(request).connection_report()


@router.get("/peripherals")
def peripherals(request: Request) -> dict[str, Any]:
    return _service(request).peripherals()


@router.get("/peripherals/camera/snapshot")
def camera_snapshot(request: Request) -> Response:
    content, media_type = _service(request).camera_snapshot()
    return Response(
        content=content,
        media_type=media_type,
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@router.get("/peripherals/aux-camera/snapshot")
def aux_camera_snapshot(request: Request) -> Response:
    content, media_type = _service(request).aux_camera_snapshot()
    return Response(
        content=content,
        media_type=media_type,
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@router.get("/safety")
def safety(
    request: Request,
    lease_id: str | None = Query(default=None),
    session_id: str | None = Query(default=None),
    require_lease: bool = Query(default=False),
) -> dict[str, Any]:
    return _service(request).safety_report(
        lease_id=lease_id, session_id=session_id, require_lease=require_lease
    )


@router.get("/diagnostics")
def diagnostics(request: Request) -> dict[str, Any]:
    return _service(request).diagnostics()


@router.get("/capabilities")
def capabilities(request: Request) -> dict[str, Any]:
    """Always-present feature registry with live availability.

    The shape is fixed: a missing dependency changes a status, never the list,
    so the console can show every surface even when the robot is offline.
    """
    return _service(request).capabilities()


@router.get("/devices")
def devices(request: Request) -> dict[str, Any]:
    """Device-first catalog with per-device, per-function availability.

    Read-only projection of configs/devices/catalog.yaml. It never opens a
    device and never changes the active binding; the binding is the backend's
    ARMPI_DEVICE setting and a restart is required to change it.
    """
    return _service(request).devices()


@router.get("/data-collection")
def data_collection() -> dict[str, Any]:
    """Read-only inventory of the teleoperation corpora this ecosystem holds.

    Projection of ``configs/data-collection/inventory.v1.json``, itself a
    snapshot of the learning-side record. It never opens a dataset and never
    changes a device binding.
    """
    try:
        return load_inventory()
    except DataCollectionError as exc:
        raise ServiceError(
            code="DATA_COLLECTION_INVALID",
            message=str(exc),
            status_code=503,
        ) from exc


@router.get("/devices/{device_id}")
def device(request: Request, device_id: str) -> dict[str, Any]:
    """One catalog entry plus the full catalog for the picker."""
    return _service(request).device(device_id)


@router.get("/gateway/v1/status")
def gateway_v1_status(request: Request) -> dict[str, Any]:
    """Read-only health/contract/state/safety probe; no lease, no motion."""
    return _service(request).gateway_v1_status()


@router.get("/gateway/v1/stream")
def gateway_v1_stream(request: Request) -> dict[str, Any]:
    """Read a short /v1/ws/state subscription; no lease, no intent."""
    return _service(request).gateway_v1_stream_probe()


@router.get("/teleop/status")
def teleop_status(request: Request) -> dict[str, Any]:
    """Read-only teleop status (loopback); stale/missing is degraded."""
    return _service(request).teleop_status()


@router.post("/teleop/stop")
def teleop_stop(request: Request, body: SystemStopIn) -> dict[str, Any]:
    """The one system write: latch the system stop. No lease, no motion."""
    return _service(request).system_stop(
        operator_id=body.operator_id, reason=body.reason
    )


router.include_router(session_router)


@router.post("/diagnostics/probe")
def probe(request: Request) -> dict[str, Any]:
    return _service(request).probe()


@router.post("/control/acquire")
def acquire(request: Request, body: LeaseIn) -> dict[str, Any]:
    return _service(request).acquire_lease(body.session_id, body.ttl_s)


@router.post("/control/heartbeat")
def heartbeat(request: Request, body: HeartbeatIn) -> dict[str, Any]:
    return _service(request).heartbeat(body.lease_id, body.session_id, body.ttl_s)


@router.post("/control/release")
def release(request: Request, body: ReleaseIn) -> dict[str, Any]:
    return _service(request).release_lease(body.lease_id, body.session_id)


@router.get("/motion/presets")
def motion_presets(request: Request) -> dict[str, Any]:
    return _service(request).motion_presets()


class TaskVerifyIn(BaseModel):
    plan_id: str | None = Field(default=None, max_length=128)


class TaskPlanIn(BaseModel):
    form: str | None = Field(default=None, max_length=64)


@router.post("/task/plan")
def task_plan(
    request: Request,
    body: TaskPlanIn | None = None,
) -> dict[str, Any]:
    return _service(request).task_plan(body.form if body else None)


@router.post("/task/verify")
def task_verify(
    request: Request,
    body: TaskVerifyIn | None = None,
) -> dict[str, Any]:
    return _service(request).task_verify(body.plan_id if body else None)


def _profile(value: ProfileIn | None) -> ProfileParams | None:
    if value is None:
        return None
    return ProfileParams(
        vmax_rad_s=value.vmax_rad_s,
        amax_rad_s2=value.amax_rad_s2,
        dt_s=value.dt_s,
    )


@router.post("/motion/preview")
def preview(request: Request, body: PreviewIn) -> dict[str, Any]:
    return _service(request).preview(
        body.session_id,
        _targets(body.targets),
        profile=_profile(body.profile),
        fast=body.fast,
    )


@router.post(
    "/motion/execute",
    dependencies=[Depends(_legacy_motion_gate)],
)
def execute(
    request: Request,
    body: ExecuteIn,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    key = body.idempotency_key or idempotency_header
    if not key:
        raise ServiceError(
            "BAD_REQUEST",
            "Idempotency-Key header or body.idempotency_key is required",
            status_code=400,
        )
    return _service(request).execute(
        session_id=body.session_id,
        lease_id=body.lease_id,
        preview_token=body.preview_token,
        command_id=body.command_id,
        targets=_targets(body.targets),
        idempotency_key=key,
        profile=_profile(body.profile),
        fast=body.fast,
    )


class ChassisPulseIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    # Same rule as ExecuteIn: the empty lease is rejected semantically (400).
    lease_id: str = Field(max_length=128)
    vx: float
    vy: float
    duty: float
    duration_s: float


@router.post(
    "/chassis/pulse",
    dependencies=[Depends(_legacy_motion_gate)],
)
def chassis_pulse(request: Request, body: ChassisPulseIn) -> dict[str, Any]:
    return _service(request).chassis_pulse(
        session_id=body.session_id,
        lease_id=body.lease_id,
        vx=body.vx,
        vy=body.vy,
        duty=body.duty,
        duration_s=body.duration_s,
    )


@router.post(
    "/motion/stop",
    dependencies=[Depends(_legacy_motion_gate)],
)
def stop(request: Request, body: StopIn) -> dict[str, Any]:
    return _service(request).stop(
        session_id=body.session_id,
        lease_id=body.lease_id,
        command_id=body.command_id,
    )


@router.get("/events")
def events(
    request: Request,
    limit: int = Query(default=200, ge=1, le=2000),
    stage: str | None = Query(default=None),
    source: str | None = Query(default=None),
    command_id: str | None = Query(default=None),
    after_seq: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return _service(request).events(
        limit=limit,
        stage=stage,
        source=source,
        command_id=command_id,
        after_seq=after_seq,
    )


@router.get("/events/export.csv", response_class=PlainTextResponse)
def export_events(request: Request) -> PlainTextResponse:
    csv_text = _service(request).export_csv()
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="armpi-events.csv"'},
    )


@router.post("/mock/faults")
def inject_fault(request: Request, body: FaultIn) -> dict[str, Any]:
    return _service(request).inject_fault(body.kind, body.joint)


@router.post("/mock/reset")
def reset_mock(request: Request) -> dict[str, Any]:
    return _service(request).reset_mock()


# --------------------------------------------------------------- trajectories
# G2 offline data paths. There is deliberately no endpoint that turns a stored
# trajectory into a motion command: replay is client-side playback only.


@router.get("/trajectories")
def list_trajectories(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return _service(request).list_trajectories(limit)


@router.post("/trajectories")
def import_trajectory(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _service(request).import_trajectory(body, source="import")


@router.post("/trajectories/demo")
def import_demo_trajectory(request: Request) -> dict[str, Any]:
    return _service(request).import_demo_trajectory()


@router.get("/trajectories/{trajectory_id}")
def get_trajectory(request: Request, trajectory_id: str) -> dict[str, Any]:
    return _service(request).get_trajectory(trajectory_id)


@router.post("/trajectories/{trajectory_id}/recompute")
def recompute_trajectory(request: Request, trajectory_id: str) -> dict[str, Any]:
    return _service(request).recompute_trajectory(trajectory_id)


@router.get("/trajectories/{trajectory_id}/export.csv", response_class=PlainTextResponse)
def export_trajectory_csv(
    request: Request,
    trajectory_id: str,
    sample: str = Query(default="feedback", pattern="^(feedback|commanded)$"),
) -> PlainTextResponse:
    filename, text = _service(request).export_trajectory_csv(trajectory_id, sample)
    return PlainTextResponse(
        content=text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/trajectories/{trajectory_id}/export.json")
def export_trajectory_json(request: Request, trajectory_id: str) -> JSONResponse:
    record = _service(request).export_trajectory_json(trajectory_id)
    return JSONResponse(
        content=record,
        headers={
            "Content-Disposition": (
                f'attachment; filename="armpi-trajectory-{trajectory_id}.json"'
            )
        },
    )


# ---------------------------------------------------------------- experiments
# G3 records experiment definitions and append-only trials. There is no
# experiment endpoint that executes motion or touches the robot adapter.


@router.get("/experiments")
def list_experiments(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return _service(request).list_experiments(limit)


@router.post("/experiments")
def create_experiment(
    request: Request, body: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    return _service(request).create_experiment(body)


@router.post("/experiments/demo")
def import_demo_experiment(request: Request) -> dict[str, Any]:
    return _service(request).import_demo_experiment()


@router.get("/experiments/{experiment_id}")
def get_experiment(request: Request, experiment_id: str) -> dict[str, Any]:
    return _service(request).get_experiment(experiment_id)


@router.post("/experiments/{experiment_id}/trials")
def record_trial(
    request: Request,
    experiment_id: str,
    body: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    return _service(request).record_trial(experiment_id, body)


@router.get("/experiments/{experiment_id}/analysis")
def experiment_analysis(request: Request, experiment_id: str) -> dict[str, Any]:
    return _service(request).experiment_analysis(experiment_id)


@router.get("/experiments/{experiment_id}/export.csv", response_class=PlainTextResponse)
def export_experiment_csv(request: Request, experiment_id: str) -> PlainTextResponse:
    filename, text = _service(request).export_experiment_csv(experiment_id)
    return PlainTextResponse(
        content=text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/experiments/{experiment_id}/export.json")
def export_experiment_json(request: Request, experiment_id: str) -> JSONResponse:
    record = _service(request).export_experiment_json(experiment_id)
    return JSONResponse(
        content=record,
        headers={
            "Content-Disposition": (
                f'attachment; filename="armpi-experiment-{experiment_id}.json"'
            )
        },
    )


# ------------------------------------------------------------------- visual
# G4 is read-only: URDF FK, camera metadata and reference bookkeeping. No
# endpoint here can move the arm or acquire a control lease.


@router.get("/visual")
def visual_snapshot(request: Request) -> dict[str, Any]:
    return _service(request).visual_snapshot()


@router.get("/visual/camera-references")
def list_camera_references(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return _service(request).list_camera_references(limit)


@router.post("/visual/camera-references")
def save_camera_reference(
    request: Request,
    body: CameraReferenceIn,
) -> dict[str, Any]:
    return _service(request).save_camera_reference(body.note)


def _console_generation(websocket: WebSocket) -> int | None:
    getter = getattr(websocket.app.state, "console_generation", None)
    return None if getter is None else int(getter())


def _console_context(websocket: WebSocket) -> str | None:
    getter = getattr(websocket.app.state, "console_context", None)
    return None if getter is None else str(getter())


def _console_is_active(
    websocket: WebSocket, generation: int | None, context: str | None
) -> bool:
    check = getattr(websocket.app.state, "console_is_active", None)
    return (
        True
        if check is None
        else bool(check(generation=generation, context=context))
    )


@router.websocket("/ws/state")
async def ws_state(websocket: WebSocket) -> None:
    if not _ws_authorized(websocket):
        await websocket.close(code=1008)
        return
    service: RobotService = websocket.app.state.service
    generation = _console_generation(websocket)
    # A browser tab stamps its device context on the socket. A socket opened
    # for an old context must not keep streaming after a switch; a socket with
    # no context (a direct child backend or a headless probe) keeps working.
    requested_context = websocket.query_params.get("context") or None
    expected_context = _console_context(websocket)
    if requested_context is not None and expected_context is not None:
        if requested_context != expected_context:
            await websocket.close(code=1008)
            return
    context = expected_context if requested_context is not None else None
    await websocket.accept()
    try:
        while True:
            if not _console_is_active(websocket, generation, context):
                await websocket.close(code=1008)
                return
            await websocket.send_json(service.get_state())
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        return
    except Exception:
        with_suppress = getattr(websocket, "close", None)
        if with_suppress is not None:
            try:
                await websocket.close()
            except Exception:
                pass


@router.websocket("/ws/events")
async def ws_events(websocket: WebSocket) -> None:
    if not _ws_authorized(websocket):
        await websocket.close(code=1008)
        return
    service: RobotService = websocket.app.state.service
    try:
        after = int(websocket.query_params.get("after", "0"))
    except ValueError:
        after = 0
    await websocket.accept()
    generation = _console_generation(websocket)
    requested_context = websocket.query_params.get("context") or None
    expected_context = _console_context(websocket)
    if requested_context is not None and expected_context is not None:
        if requested_context != expected_context:
            await websocket.close(code=1008)
            return
    context = expected_context if requested_context is not None else None
    try:
        while True:
            if not _console_is_active(websocket, generation, context):
                await websocket.close(code=1008)
                return
            payload = service.events(after_seq=after, limit=100)
            items = sorted(payload["items"], key=lambda item: item["seq"])
            for item in items:
                if not _console_is_active(websocket, generation, context):
                    await websocket.close(code=1008)
                    return
                await websocket.send_json(item)
                after = max(after, int(item["seq"]))
            # No events means no send to detect a closed browser. Observe the
            # disconnect while retaining the fixed poll interval for live tabs.
            try:
                async with asyncio.timeout(0.25):
                    while True:
                        if (await websocket.receive())["type"] == "websocket.disconnect":
                            return
            except TimeoutError:
                pass
    except WebSocketDisconnect:
        return
    except Exception:
        try:
            await websocket.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# PiPER capture service (operator-side HTTP service; the Studio only relays)
# ---------------------------------------------------------------------------

@router.get("/piper/observer-status")
def piper_observer_status(request: Request) -> dict[str, Any]:
    client = request.app.state.piper_observer
    if client is None:
        raise ServiceError("PIPER_OBSERVER_UNCONFIGURED", "PiPER 实机反馈尚未配置。", status_code=503)
    try:
        return client.status().model_dump()
    except (OSError, ValueError) as exc:
        raise ServiceError("PIPER_OBSERVER_UNAVAILABLE", "无法读取 Orin 的 PiPER 反馈。", status_code=502) from exc


@router.get("/agx/operator-status")
def agx_operator_status(request: Request) -> dict[str, Any]:
    client = request.app.state.agx_operator
    if client is None:
        raise ServiceError("AGX_OPERATOR_UNCONFIGURED", "钛虎 AGX 的 Operator 状态接口尚未配置。", status_code=503)
    try:
        return client.status()
    except (OSError, ValueError) as exc:
        raise ServiceError("AGX_OPERATOR_UNAVAILABLE", "无法读取钛虎 AGX 的 Operator 状态。", status_code=502) from exc


@router.get("/agx/nrp-status")
def agx_nrp_status(request: Request) -> dict[str, Any]:
    client = request.app.state.agx_nrp
    if client is None:
        raise ServiceError("AGX_NRP_UNCONFIGURED", "钛虎 AGX 的 NRP 镜像尚未配置。", status_code=503)
    try:
        return client.status()
    except (OSError, ValueError) as exc:
        raise ServiceError("AGX_NRP_UNAVAILABLE", "无法读取钛虎 AGX 的 NRP 镜像。", status_code=502) from exc


# ---------------------------------------------------------------------------
# PiPER X replay (system /v1 gateway; the Studio forwards intent only)
# ---------------------------------------------------------------------------

router.include_router(piper_replay_router)
router.include_router(capture_router)
