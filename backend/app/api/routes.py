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

from .ckw_review import router as ckw_review_router

router = APIRouter(prefix="/api")
capture_router = APIRouter(prefix="/capture")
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


class SessionOpenIn(BaseModel):
    operator: str = Field(min_length=1, max_length=128)
    purpose: str = Field(min_length=1, max_length=500)
    robot_id: str | None = Field(default=None, max_length=128)


class SessionIdIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)


class SessionReasonIn(SessionIdIn):
    reason: str = Field(default="operator request", max_length=500)


class JointIntentIn(SessionIdIn):
    # Optional: with both fields empty the Studio requests a short-lived lease
    # from the system gateway for this intent and releases it afterwards.
    lease_id: str = Field(default="", max_length=128)
    holder: str = Field(default="", max_length=128)
    joint: str = Field(min_length=1, max_length=64)
    target_rad: float
    duration_s: float = Field(default=1.0, gt=0, le=30)
    max_velocity_rad_s: float = Field(default=0.35, gt=0, le=4.0)


class GripperIntentIn(SessionIdIn):
    lease_id: str = Field(default="", max_length=128)
    holder: str = Field(default="", max_length=128)
    position_rad: float
    duration_s: float = Field(default=1.0, gt=0, le=30)
    max_velocity_rad_s: float = Field(default=0.5, gt=0, le=4.0)


class FaultIn(BaseModel):
    kind: str = Field(min_length=1, max_length=64)
    joint: str | None = Field(default=None, max_length=64)


class CameraReferenceIn(BaseModel):
    note: str = Field(default="", max_length=500)


def _service(request: Request) -> RobotService:
    return request.app.state.service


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


@router.post("/session/open")
def session_open(request: Request, body: SessionOpenIn) -> dict[str, Any]:
    return _service(request).session_open(
        body.operator, body.purpose, body.robot_id
    )


@router.post("/session/authorize")
def session_authorize(request: Request, body: SessionIdIn) -> dict[str, Any]:
    return _service(request).session_authorize(body.session_id)


@router.post("/session/degrade")
def session_degrade(request: Request, body: SessionReasonIn) -> dict[str, Any]:
    return _service(request).session_degrade(body.session_id, body.reason)


@router.post("/session/close")
def session_close(request: Request, body: SessionReasonIn) -> dict[str, Any]:
    return _service(request).session_close(body.session_id, body.reason)


@router.post("/session/intent/joint")
def session_intent_joint(request: Request, body: JointIntentIn) -> dict[str, Any]:
    service = _service(request)
    require_system_intent(service.settings, "POST /api/session/intent/joint")
    return service.session_intent_joint(
        body.session_id,
        body.lease_id,
        body.joint,
        body.target_rad,
        body.duration_s,
        body.max_velocity_rad_s,
        holder=body.holder,
    )


@router.post("/session/intent/gripper")
def session_intent_gripper(request: Request, body: GripperIntentIn) -> dict[str, Any]:
    service = _service(request)
    require_system_intent(service.settings, "POST /api/session/intent/gripper")
    return service.session_intent_gripper(
        body.session_id,
        body.lease_id,
        body.position_rad,
        body.duration_s,
        body.max_velocity_rad_s,
        holder=body.holder,
    )


@router.get("/session/current")
def session_current(request: Request) -> dict[str, Any]:
    return _service(request).session_current()


@router.get("/session/list")
def session_list(request: Request, limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
    return _service(request).session_list(limit)


@router.get("/session/{session_id}/export")
def session_export(request: Request, session_id: str) -> dict[str, Any]:
    return _service(request).session_export(session_id)


@router.get("/session/{session_id}/analysis")
def session_analysis(request: Request, session_id: str) -> dict[str, Any]:
    return _service(request).session_analysis(session_id)


@router.get("/session/{session_id}/analysis/export")
def session_analysis_export(request: Request, session_id: str) -> dict[str, Any]:
    return _service(request).session_analysis_export(session_id)


@router.get("/session/{session_id}")
def session_get(request: Request, session_id: str) -> dict[str, Any]:
    return _service(request).session_get(session_id)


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

class CaptureEpisodePatchIn(BaseModel):
    """Edit one recorded episode. Only the listed fields change."""

    task: str | None = Field(default=None, min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=500)
    excluded: bool | None = None


class CaptureEpisodeStartIn(BaseModel):
    task: str = Field(min_length=1, max_length=200)
    dataset_kind: Literal["observation", "dual"] | None = None


class CaptureEpisodeStopIn(BaseModel):
    save: bool = True


class CapturePreviewIn(BaseModel):
    enabled: StrictBool


def _capture_client(request: Request) -> CaptureWebClient:
    target = request.query_params.get("target")
    if target is not None and target not in TARGETS:
        raise ServiceError("CAPTURE_TARGET_UNKNOWN", "采集主机不存在。", status_code=404)
    client = (request.app.state.capture_targets.get(target)
              if target is not None else getattr(request.app.state, "capture", None))
    if target is not None and client is None:
        raise ServiceError("CAPTURE_TARGET_UNCONFIGURED", "这台主机还没有接入采集服务。", status_code=503)
    if client is None:
        raise ServiceError(
            "CAPTURE_NOT_CONFIGURED",
            "capture service is not configured (set JCHENG_CAPTURE_URL)",
            status_code=503,
        )
    return client


def _capture_call(call: Any) -> dict[str, Any]:
    """Translate an upstream failure into a Studio error without leaking it."""
    try:
        return call()
    except CaptureWebError as exc:
        status = exc.status or 502
        if 400 <= status < 500:
            # Preserve conflict/validation statuses that operators must
            # distinguish; upstream 401/403 (capture token, not Studio auth)
            # and legacy 404s stay a plain 400 with upstream_status in details.
            mapped = status if status in {409, 422} else 400
        else:
            mapped = 502
        raise ServiceError(
            "CAPTURE_WEB_ERROR",
            str(exc),
            status_code=mapped,
            details={"upstream_status": exc.status},
        ) from exc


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


@capture_router.get("/targets")
def capture_targets(request: Request) -> dict[str, Any]:
    return {"targets": [
        {"id": target, "label": label, "configured": target in request.app.state.capture_targets}
        for target, label in TARGETS.items()
    ]}


@capture_router.get("/status")
def capture_status(request: Request) -> dict[str, Any]:
    """Connection, dataset summary and conversion progress from the service."""
    return _capture_call(_capture_client(request).status)


@capture_router.get("/tasks")
def capture_tasks(request: Request) -> dict[str, Any]:
    return _capture_call(_capture_client(request).tasks)


@capture_router.get("/episodes")
def capture_episodes(request: Request, allow_legacy_status: bool = False) -> dict[str, Any]:
    return _capture_call(
        lambda: _capture_client(request).episodes(allow_legacy_status=allow_legacy_status)
    )


@capture_router.patch("/episodes/{index}")
def capture_episode_patch(
    index: int, body: CaptureEpisodePatchIn, request: Request
) -> dict[str, Any]:
    """Edit the task label, note or exclusion flag of one episode."""
    client = _capture_client(request)
    return _capture_call(
        lambda: client.patch_episode(
            index,
            task=body.task,
            note=body.note,
            excluded=body.excluded,
            revision=request.headers.get("if-match"),
        )
    )


@capture_router.delete("/episodes/{index}")
def capture_episode_delete(index: int, request: Request) -> dict[str, Any]:
    """Mark one episode deleted (excluded from the next training export)."""
    client = _capture_client(request)
    return _capture_call(
        lambda: client.delete_episode(index, revision=request.headers.get("if-match"))
    )


@capture_router.post("/episode/start")
def capture_episode_start(body: CaptureEpisodeStartIn, request: Request) -> dict[str, Any]:
    client = _capture_client(request)
    if body.dataset_kind is not None and request.query_params.get("target") != "titan-agx":
        raise ServiceError(
            "CAPTURE_DATASET_KIND",
            "Dataset kind is only configurable for Titan AGX",
            status_code=422,
        )
    options = {"dataset_kind": body.dataset_kind} if body.dataset_kind is not None else {}
    return _capture_call(lambda: client.episode_start(body.task, **options))


@capture_router.post("/connect")
def capture_connect(request: Request) -> dict[str, Any]:
    """Ask the operator service to connect the leader/follower and cameras."""
    return _capture_call(lambda: _capture_client(request).connect())


@capture_router.post("/disconnect")
def capture_disconnect(request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).disconnect())


@capture_router.post("/episode/stop")
def capture_episode_stop(body: CaptureEpisodeStopIn, request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).episode_stop(save=body.save))


@capture_router.post("/teleop/start")
def capture_teleop_start(request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).teleop_start())


@capture_router.post("/teleop/stop")
def capture_teleop_stop(request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).teleop_stop())


@capture_router.post("/preview")
def capture_preview(body: CapturePreviewIn, request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).set_preview(enabled=body.enabled))


@capture_router.post("/pause")
def capture_pause(request: Request) -> dict[str, Any]:
    return _capture_call(_capture_client(request).pause)


@capture_router.post("/quit")
def capture_quit(request: Request) -> dict[str, Any]:
    return _capture_call(_capture_client(request).quit)


@capture_router.post("/convert")
def capture_convert(request: Request) -> dict[str, Any]:
    """Build the training dataset from the current episode edits."""
    return _capture_call(lambda: _capture_client(request).convert())


@capture_router.get("/stream/{camera}")
def capture_stream(camera: str, request: Request) -> StreamingResponse:
    """Relay one upstream MJPEG preview to the browser."""
    client = _capture_client(request)
    try:
        stream = client.stream(camera)
    except CaptureWebError as exc:
        raise ServiceError(
            "CAPTURE_WEB_ERROR",
            str(exc),
            status_code=502,
            details={"upstream_status": exc.status},
        ) from exc

    def relay():
        try:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            stream.close()

    return StreamingResponse(relay(), media_type=stream.content_type)


# ---------------------------------------------------------------------------
# PiPER X replay (system /v1 gateway; the Studio forwards intent only)
# ---------------------------------------------------------------------------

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


@router.get("/piper/replay/status")
def piper_replay_status(request: Request) -> dict[str, Any]:
    """Gateway health, live state and safety for the replay surface."""
    return _service(request).piper_replay_status()


@router.get("/piper/replay/trajectories")
def piper_replay_trajectories(request: Request) -> dict[str, Any]:
    """Registered replay trajectories from the system gateway."""
    return _service(request).piper_replay_trajectories()


@router.get("/piper/replay/trajectories/{trajectory_id}")
def piper_replay_trajectory(trajectory_id: str, request: Request) -> dict[str, Any]:
    return _service(request).piper_replay_trajectory(trajectory_id)


@router.post("/piper/replay/trajectories")
def piper_replay_import(body: dict[str, Any], request: Request) -> dict[str, Any]:
    """Import one Studio-local replay JSON (an exported episode or plan)."""
    return _service(request).piper_replay_import(body)


@router.post("/piper/replay/smoke")
def piper_replay_smoke(request: Request) -> dict[str, Any]:
    """Create a measured-relative 4-waypoint smoke plan in the local store."""
    return _service(request).piper_replay_smoke()


@router.post("/piper/replay/poses/{pose_id}/plan")
def piper_replay_pose_plan(pose_id: str, request: Request) -> dict[str, Any]:
    """Create a measured-to-registered-pose trajectory in the local store."""
    return _service(request).piper_replay_pose_plan(pose_id)


@router.post("/piper/replay/validate")
def piper_replay_validate(
    body: PiperReplayValidateIn, request: Request
) -> dict[str, Any]:
    """Preview a replay: the system validates it against its runtime profile."""
    return _service(request).piper_replay_validate(
        trajectory_id=body.trajectory_id,
        lease_id=body.lease_id,
        holder=body.holder,
    )


@router.post("/piper/replay/execute")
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


@router.get("/piper/replay/operations")
def piper_replay_operations(
    request: Request, limit: int = Query(default=50, ge=1, le=200)
) -> dict[str, Any]:
    """Recent replay operations, including unresolved UNKNOWN outcomes."""
    return _service(request).piper_replay_operations(limit)


@router.post("/piper/replay/operations/{operation_id}/recover")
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


@router.post("/piper/replay/operations/{operation_id}/release-lease")
def piper_replay_release_lease(
    operation_id: str, request: Request
) -> dict[str, Any]:
    """Explicitly release the held lease of a resolved operation."""
    return _service(request).piper_replay_release_lease(operation_id)


router.include_router(capture_router)
