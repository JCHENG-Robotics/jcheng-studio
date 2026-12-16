"""Device console router.

One Studio SPA, one active logical console. Each console is a separate Studio
backend built by :func:`app.main.create_app` with its own device binding,
``RobotService``, state, DB and safety gate. The router serves the SPA, proxies
``/api`` (including WebSockets and MJPEG relays) to the active console, and
exposes the console registry plus a guarded switch endpoint.

The router owns no device, lease or motion path. It does not start or stop
operator-side services: the PiPER capture service and the system gateway remain
external and mutually exclusive writers. A switch is refused while the current
console reports an active local UI lease, an active system motion or a latched
stop; a motion-capable switch needs explicit confirmation.

The child backends are logical, not OS processes: each has its own service and
adapter instance, so state and safety are never mixed. A process-level
supervisor would be a deployment refinement, not a safety requirement.
"""

from __future__ import annotations

import asyncio
import os
import threading
import uuid
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from . import __version__
from .auth import AuthMiddleware, LoginThrottle, SessionStore, auth_routes
from .config import DEFAULT_CONSOLES, Settings, _alias
from .console_config import (
    ConsoleCatalog,
    ConsoleCatalogError,
    ConsoleConfig,
    load_console_catalog,
)
from .domain.device_catalog import load_device_catalog
from .domain.enums import Mode
from .adapters.capture_targets import configured_targets
from .adapters.capture_web import CaptureWebClient
from .adapters.gateway_v1 import SAFETY_STATES
from .api.routes import capture_router
from .errors import ServiceError
from .main import SPAStaticFiles, create_app, install_exception_handlers
from .workstation import register_workstation
from .dexhand_sim import register_dexhand_sim

ROUTER_PATHS = ("/api/consoles", "/api/active-device")
ROUTER_PREFIX = "/api/router/"
DEVICE_HEADER = "X-Studio-Device"
CONTEXT_HEADER = "X-Studio-Context"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# A system stop is a safety action, never a device-context-fenced write.
STOP_PATHS = ("/api/teleop/stop", "/api/motion/stop")
BUSY_REASONS = {
    "LEASE_ACTIVE",
    "MOTION_ACTIVE",
    "STOP_LATCHED",
    "SAFETY_FAULT",
    "STATUS_UNKNOWN",
}


class ActiveDeviceIn(BaseModel):
    device_id: str = Field(min_length=1, max_length=64)
    confirm: bool = False


class DeviceStopIn(BaseModel):
    operator_id: str = Field(min_length=1, max_length=128)
    reason: str = Field(default="operator stop from the console", max_length=500)


def _raw_env(name: str) -> str | None:
    value = (os.getenv(name) or "").strip()
    return value or None


def child_settings(base: Settings, console: ConsoleConfig) -> Settings:
    """Build one console's settings without inheriting another console's paths.

    URLs come from the environment, never from the console file. A mock console
    gets no system gateway coordinates; the loader already rejects a config that
    tries to combine them.
    """

    root = Path(base.db_path).parent / "consoles"
    v1_url = _raw_env("ARMPI_GATEWAY_V1_URL")
    v1_token = _raw_env("ARMPI_GATEWAY_V1_TOKEN")
    v1_hash = _raw_env("ARMPI_GATEWAY_V1_CONTRACT_HASH")
    capture_url = _raw_env("JCHENG_CAPTURE_URL")
    capture_token = _raw_env("JCHENG_CAPTURE_TOKEN")
    legacy_url = _raw_env("ARMPI_GATEWAY_URL")
    legacy_token = _raw_env("ARMPI_GATEWAY_TOKEN")
    camera_url = _raw_env("ARMPI_CAMERA_GATEWAY_URL")
    camera_token = _raw_env("ARMPI_CAMERA_GATEWAY_TOKEN") or legacy_token
    return replace(
        base,
        mode=Mode(console.mode),
        device_id=console.device_id,
        db_path=root / f"{console.device_id}.db",
        session_db_path=root / f"sessions-{console.device_id}.db",
        session_export_dir=root / f"exports-{console.device_id}",
        hardware_motion_enabled=False,
        supervised_motion=False,
        motion_scope="step",
        takeover_acknowledged=False,
        demo=False,
        legacy_motion_enabled=False,
        system_intent_enabled=False,
        # The router is the single authentication boundary. Child apps are
        # in-process and must not run a second, independent session table.
        api_token=None,
        gateway_url=legacy_url if console.legacy_gateway else None,
        gateway_token=legacy_token if console.legacy_gateway else None,
        camera_gateway_url=camera_url if console.legacy_gateway else None,
        camera_gateway_token=camera_token if console.legacy_gateway else None,
        gateway_v1_url=v1_url if console.gateway_v1 else None,
        gateway_v1_token=v1_token if console.gateway_v1 else None,
        gateway_v1_contract_hash=v1_hash if console.gateway_v1 else None,
        capture_url=capture_url if console.capture else None,
        capture_token=capture_token if console.capture else None,
        piper_replay_enabled=console.piper_replay,
        # A gateway-bound console may expose the system stop even without the
        # replay surface, provided the deployment enabled the stop explicitly.
        system_stop_enabled=(
            console.piper_replay or (console.gateway_v1 and base.system_stop_enabled)
        ),
        startup_warnings=(),
        port=0,
    )


def _busy_reason(console: ConsoleConfig, child: FastAPI) -> str | None:
    """Return why the current console must not be switched away from.

    A configured replay gateway must report a valid idle safety state.
    With no replay gateway configured, only local leases can block switching.
    """

    service = getattr(child.state, "service", None)
    if service is None:
        return "STATUS_UNKNOWN" if console.piper_replay else None
    try:
        snapshot = service.leases.snapshot()
    except Exception:  # noqa: BLE001 - unknown lease state is never idle
        return "STATUS_UNKNOWN"
    if snapshot:
        return "LEASE_ACTIVE"
    if console.device_id == "rokae.ar5":
        workbench = child.state.agx_workbench
        if workbench is not None and workbench.control_enabled:
            try:
                lease = workbench.status()["lease_active"]
            except (OSError, ValueError):
                return "STATUS_UNKNOWN"
            if lease is not False:
                return "LEASE_ACTIVE" if lease is True else "STATUS_UNKNOWN"
    if not console.piper_replay or not child.state.settings.gateway_v1_url:
        return None
    try:
        status = service.piper_replay_status()
    except Exception:  # noqa: BLE001 - unknown state is never idle
        return "STATUS_UNKNOWN"
    return _status_busy_reason(status)


def _status_busy_reason(status: Any) -> str | None:
    """Map a replay status payload to a busy reason, fail-closed on unknowns.

    A disabled replay surface or an unreachable gateway has no reachable
    motion source to lose sight of, so it does not block switching away from
    the console. A reachable gateway with an incomplete or unrecognized
    safety payload is still unknown and blocks.
    """
    if not isinstance(status, dict):
        return "STATUS_UNKNOWN"
    if status.get("enabled") is not True:
        return None
    if status.get("reachable") is False:
        return None
    if status.get("reachable") is not True:
        return "STATUS_UNKNOWN"
    safety = status.get("safety")
    if not isinstance(safety, dict):
        return "STATUS_UNKNOWN"
    state = safety.get("state")
    stop_latched = safety.get("stop_latched")
    if state not in SAFETY_STATES or not isinstance(stop_latched, bool):
        return "STATUS_UNKNOWN"
    if stop_latched or state == "STOP_LATCHED":
        return "STOP_LATCHED"
    if state == "MOTION_ACTIVE":
        return "MOTION_ACTIVE"
    if state == "FAULT":
        return "SAFETY_FAULT"
    if state not in {"DISARMED", "ARMED_IDLE"}:
        return "STATUS_UNKNOWN"
    return None


class DeviceProxyMiddleware:
    """Forward every non-router ``/api`` request to the active child backend."""

    def __init__(self, app: ASGIApp, state: dict[str, Any]) -> None:
        self.app = app
        self.state = state

    @staticmethod
    async def _acquire_guard(guard: threading.Lock) -> None:
        """Acquire a thread lock without leaking it on request cancellation."""
        future = asyncio.ensure_future(asyncio.to_thread(guard.acquire))
        try:
            await asyncio.shield(future)
        except asyncio.CancelledError:
            def release_if_acquired(done: asyncio.Future) -> None:
                try:
                    done.result()
                except BaseException:  # noqa: BLE001 - acquisition failed
                    return
                guard.release()
            future.add_done_callback(release_if_acquired)
            raise

    @staticmethod
    def _header(scope: Scope, name: str) -> str:
        wanted = name.lower().encode("latin-1")
        for key, value in scope.get("headers", []):
            if key.lower() == wanted:
                return value.decode("latin-1", "replace").strip()
        return ""

    @staticmethod
    def _is_device_stop(path: str) -> bool:
        parts = path.strip("/").split("/")
        return (
            len(parts) == 4
            and parts[0] == "api"
            and parts[1] == "devices"
            and bool(parts[2])
            and parts[3] == "stop"
        )

    @staticmethod
    def _is_child_stop(path: str, method: str) -> bool:
        return method in UNSAFE_METHODS and path in STOP_PATHS

    async def _reject_context(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        *,
        code: str,
        message: str,
    ) -> None:
        active = self.state["active"]
        response = JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "details": {
                        "active_device_id": active,
                        "context": self.state["context"],
                        "hint": "refresh the device catalog and retry from the "
                        "current console; the request was not forwarded",
                    },
                }
            },
        )
        await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"}:
            path = scope.get("path", "")
            is_stop = scope["type"] == "http" and self._is_device_stop(path)
            is_auth = path.startswith("/api/auth/")
            if (
                path.startswith("/api")
                and path not in ROUTER_PATHS
                and not path.startswith((ROUTER_PREFIX, "/api/capture/"))
                and not is_stop
                and not is_auth
            ):
                if scope["type"] == "http" and self._is_child_stop(path, scope.get("method", "")):
                    # A stop is never fenced behind the UI context: a stale tab
                    # after a console switch must still be able to stop the
                    # device it is viewing (the active child).
                    child = self.state["children"].get(self.state["active"])
                    if child is not None:
                        child_scope = dict(scope)
                        child_scope["app"] = child
                        await child(child_scope, receive, send)
                        return
                if scope["type"] == "http" and scope.get("method") in UNSAFE_METHODS:
                    # Serialize an unsafe write with device switching so the
                    # context check, the busy check and the commit share one
                    # order. The lock is acquired off the event loop; a slow
                    # write holds it (the switch waits), but the explicit
                    # device stop route never takes it.
                    guard = self.state.get("switch_lock")
                    locked = False
                    if guard is not None:
                        await self._acquire_guard(guard)
                        locked = True
                    try:
                        active = self.state["active"]
                        context = self.state["context"]
                        supplied_device = self._header(scope, DEVICE_HEADER)
                        supplied_context = self._header(scope, CONTEXT_HEADER)
                        if not supplied_device or not supplied_context:
                            await self._reject_context(
                                scope,
                                receive,
                                send,
                                code="DEVICE_CONTEXT_REQUIRED",
                                message=(
                                    "this write must name its device and console "
                                    "context; refresh the console and retry"
                                ),
                            )
                            return
                        if supplied_device != active or supplied_context != context:
                            await self._reject_context(
                                scope,
                                receive,
                                send,
                                code="DEVICE_CONTEXT_CHANGED",
                                message=(
                                    "the device console changed; the stale request "
                                    "was not forwarded to the new device"
                                ),
                            )
                            return
                        child = self.state["children"].get(supplied_device)
                        if child is not None:
                            child_scope = dict(scope)
                            child_scope["app"] = child
                            await child(child_scope, receive, send)
                            return
                    finally:
                        if locked:
                            guard.release()
                else:
                    if scope["type"] == "http":
                        supplied_device = self._header(scope, DEVICE_HEADER)
                        supplied_context = self._header(scope, CONTEXT_HEADER)
                        if (supplied_device or supplied_context) and (
                            supplied_device != self.state["active"]
                            or supplied_context != self.state["context"]
                        ):
                            await self._reject_context(
                                scope,
                                receive,
                                send,
                                code="DEVICE_CONTEXT_CHANGED",
                                message=(
                                    "the device console changed; the stale read "
                                    "was not forwarded to the new device"
                                ),
                            )
                            return
                    child = self.state["children"].get(self.state["active"])
                    if child is not None:
                        child_scope = dict(scope)
                        child_scope["app"] = child
                        await child(child_scope, receive, send)
                        return
        await self.app(scope, receive, send)


def _router_payload(
    catalog: ConsoleCatalog, active_device_id: str, context: str
) -> dict[str, Any]:
    return catalog.to_public_dict(
        active_device_id=active_device_id, context=context
    )


def create_router_app(
    settings: Settings | None = None,
    *,
    consoles_path: str | Path | None = None,
    clock: Callable[[], float] | None = None,
    initial_device: str | None = None,
) -> FastAPI:
    base = settings or Settings.from_env()
    device_catalog = load_device_catalog(base.device_catalog_path)
    path = Path(
        consoles_path
        or _alias("JCHENG_STUDIO_CONSOLES", "ARMPI_CONSOLES_CONFIG")
        or DEFAULT_CONSOLES
    )
    try:
        console_catalog = load_console_catalog(path, device_catalog)
    except ConsoleCatalogError as exc:
        raise ValueError(f"invalid console config: {exc}") from exc

    requested = (
        initial_device
        or _alias("JCHENG_STUDIO_CONSOLE_DEVICE", "ARMPI_CONSOLE_DEVICE")
        or _alias("JCHENG_STUDIO_DEVICE", "ARMPI_DEVICE")
        or ""
    ).strip()
    if requested:
        if console_catalog.get(requested) is None:
            raise ValueError(
                f"unknown console device {requested!r}; known devices: "
                f"{', '.join(console_catalog.device_ids())}"
            )
        active_device = requested
    else:
        active_device = console_catalog.default_device
    children: dict[str, FastAPI] = {
        console.device_id: create_app(
            child_settings(base, console), clock=clock, serve_frontend=False
        )
        for console in console_catalog.consoles
    }
    switch_lock = threading.Lock()
    # The epoch makes the context survive a process restart: a stale tab from
    # the previous process can never match a fresh generation that restarted
    # from zero.
    epoch = uuid.uuid4().hex
    state: dict[str, Any] = {
        "active": active_device,
        "generation": 0,
        "epoch": epoch,
        "context": f"{epoch}:0",
        "switch_lock": switch_lock,
        "consoles": {console.device_id: console for console in console_catalog.consoles},
        "children": children,
        "catalog": console_catalog,
    }
    for device_id, child in children.items():
        # Read-only binding check for the child's WebSocket loops: a socket
        # opened on the old active device must stop streaming after a switch.
        child.state.console_is_active = (
            lambda device_id=device_id, generation=None, context=None: (
                state["active"] == device_id
                and (generation is None or state["generation"] == generation)
                and (context is None or state["context"] == context)
            )
        )
        child.state.console_generation = lambda: state["generation"]
        child.state.console_context = lambda: state["context"]

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with AsyncExitStack() as stack:
            for child in children.values():
                await stack.enter_async_context(child.router.lifespan_context(child))
                # Each child computes its own device-scoped capture targets;
                # overwriting them here would widen a child's observation set.
                child.state.service.vla_devices = getattr(app.state, "vla_devices", frozenset())
            yield

    app = FastAPI(
        title="JCHENG Studio console router",
        version=__version__,
        description=(
            "One SPA, one active logical device console. The router owns no "
            "device, lease or motion path; switching is a guarded HTTP route."
        ),
        lifespan=lifespan,
    )
    app.state.settings = base
    app.state.console_catalog = console_catalog
    app.state.router = state
    app.state.capture_targets = configured_targets(base.capture_timeout_s)
    app.state.capture = (
        CaptureWebClient(base.capture_url, token=base.capture_token, timeout_s=base.capture_timeout_s)
        if base.capture_url else None
    )
    app.include_router(capture_router, prefix="/api")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=[
            "Content-Type",
            "Idempotency-Key",
            "X-Armpi-Token",
            "X-ERCS-UI-SESSION",
            "X-ERCS-AUTH-SESSION",
            DEVICE_HEADER,
            CONTEXT_HEADER,
        ],
    )
    app.add_middleware(DeviceProxyMiddleware, state=state)

    sessions = SessionStore()
    throttle = LoginThrottle()
    app.state.auth_sessions = sessions
    app.state.login_throttle = throttle
    auth_routes(app)
    app.add_middleware(
        AuthMiddleware,
        token=base.api_token,
        sessions=sessions,
        allowed_origins=base.allowed_origins,
    )

    install_exception_handlers(app)

    workstation_port = _raw_env("JCHENG_WORKSTATION_PORT")
    register_workstation(app, int(workstation_port) if workstation_port else None)
    if workstation_port:
        register_dexhand_sim(app)

    @app.get("/api/consoles")
    def consoles(request: Request) -> dict[str, Any]:
        return _router_payload(
            request.app.state.console_catalog, state["active"], state["context"]
        )

    @app.post("/api/active-device")
    def activate_device(body: ActiveDeviceIn, request: Request) -> dict[str, Any]:
        target = state["consoles"].get(body.device_id.strip())
        if target is None:
            raise ServiceError(
                "CONSOLE_NOT_FOUND",
                f"device {body.device_id!r} has no console entry",
                status_code=404,
                details={"known": list(state["consoles"])},
            )
        # One linearization point for the current identity, same-device check,
        # current child resolution, busy probe, confirmation and commit.
        # Control lease admission takes the same lock.
        with state["switch_lock"]:
            current_device = state["active"]
            if target.device_id == current_device:
                return {
                    "active_device_id": current_device,
                    "previous_device_id": current_device,
                    "console": target.to_public_dict(active=True),
                }
            current = state["consoles"][current_device]
            busy = _busy_reason(current, state["children"][current_device])
            if busy in BUSY_REASONS:
                raise ServiceError(
                    "CONSOLE_BUSY",
                    f"cannot switch consoles while {busy.lower().replace('_', ' ')}",
                    status_code=409,
                    details={"reason": busy, "device_id": current_device},
                )
            confirm_required = (
                current.motion_capable
                or target.motion_capable
            )
            if confirm_required and not body.confirm:
                raise ServiceError(
                    "CONSOLE_CONFIRM_REQUIRED",
                    "switching a motion-capable console requires explicit confirmation",
                    status_code=409,
                    details={"reason": busy, "device_id": current_device},
                )
            state["active"] = target.device_id
            state["generation"] += 1
            state["context"] = f"{epoch}:{state['generation']}"
        return {
            "active_device_id": target.device_id,
            "previous_device_id": current_device,
            "context": state["context"],
            "console": target.to_public_dict(active=True),
        }

    @app.post("/api/devices/{device_id}/stop")
    def device_stop(device_id: str, body: DeviceStopIn) -> dict[str, Any]:
        """Request the system stop of the *named* device console.

        This route deliberately bypasses the active-context check: an operator
        may need to stop the device they were just viewing after a switch. The
        target is explicit in the path, authentication still applies, and the
        request is forwarded to that device's own gateway. It never follows
        the mutable active pointer.
        """
        child = state["children"].get(device_id)
        if child is None:
            raise ServiceError(
                "CONSOLE_NOT_FOUND",
                f"device {device_id!r} has no console entry",
                status_code=404,
                details={"known": list(state["children"])},
            )
        service = getattr(child.state, "service", None)
        if service is None:
            raise ServiceError(
                "CONSOLE_NOT_READY",
                "the device console is not ready",
                status_code=503,
            )
        result = service.system_stop(
            operator_id=body.operator_id, reason=body.reason
        )
        accepted = bool(result.get("accepted"))
        return {
            **result,
            "device_id": device_id,
            "stop_requested": True,
            "physical_confirmation": "unverified",
            "layers": {
                "requested": True,
                "gateway_accepted": accepted,
                "physical_validated": False,
            },
        }

    if (base.frontend_dist / "index.html").is_file():
        app.mount(
            "/",
            SPAStaticFiles(directory=str(base.frontend_dist), html=True),
            name="frontend",
        )
    return app
