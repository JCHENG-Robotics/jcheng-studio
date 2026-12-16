"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import contextlib
import os
import uuid
from contextlib import asynccontextmanager
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import Scope

from . import __version__
from .adapters.agx_nrp import AgxNrpClient
from .adapters.agx_workbench import AgxWorkbenchClient
from .api.agx_workbench import router as agx_workbench_router
from .adapters.agx_operator import AgxOperatorClient
from .adapters.piper_observer import PiperObserverClient
from .adapters.capture_web import CaptureWebClient
from .adapters.capture_targets import CaptureGroup, configured_targets
from .adapters.hardware import HardwareAdapter
from .adapters.mock import MockRobotAdapter
from .api.routes import router
from .auth import AuthMiddleware, LoginThrottle, SessionStore, auth_routes
from .config import Settings
from .domain.enums import Mode
from .errors import ServiceError
from .persistence.store import EventStore
from .service import RobotService


class SPAStaticFiles(StaticFiles):
    """Static files with an index.html fallback for client-side routes.

    The frontend uses history routing (`/joints`, `/settings`, ...). Serving
    `dist/` with a plain StaticFiles mount returns 404 for a deep link because
    no such file exists. Fall back to index.html for non-API paths so the
    router can handle them; keep unknown `/api/...` paths as real 404s.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        if path == "api" or path.startswith("api/"):
            return await super().get_response(path, scope)
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            # A missing hashed asset is a real 404; never serve the SPA shell
            # (or its no-store/caching headers) in place of a script or style.
            if exc.status_code != 404 or path.startswith("assets/"):
                raise
            response = await super().get_response("index.html", scope)
        self._apply_cache_headers(path, response)
        return response

    @staticmethod
    def _apply_cache_headers(path: str, response: Response) -> None:
        """Keep the SPA shell revalidated; hashed assets can be cached forever.

        Without this the browser heuristically caches index.html while the
        rebuild deletes the asset hashes it referenced, so the UI keeps running
        an old bundle (missing newer pages) until a cache-busted reload.
        """
        name = path.rsplit("/", 1)[-1]
        is_html = response.headers.get("content-type", "").startswith("text/html")
        if is_html or name.endswith(".html") or name in ("", ".", "index"):
            response.headers["Cache-Control"] = "no-store, must-revalidate"
        elif path.startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"


def install_exception_handlers(app: FastAPI) -> None:
    """Register the shared structured error envelope on an app or router."""

    @app.exception_handler(ServiceError)
    async def service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                },
                "trace_id": uuid.uuid4().hex,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "BAD_REQUEST",
                    "message": "request validation failed",
                    "details": {"errors": exc.errors()},
                },
                "trace_id": uuid.uuid4().hex,
            },
        )


async def _ticker(service: RobotService) -> None:
    failures = 0
    while True:
        # The adapter talks to the gateway over blocking urllib. Keep that
        # timeout off the event loop; sync HTTP handlers already run in the
        # AnyIO worker pool, so the ticker must not be the only blocking path.
        try:
            await asyncio.to_thread(service.tick)
            failures = 0
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - one bad tick must not kill telemetry
            failures += 1
            service.record_tick_failure(exc)
        delay = 0.05 if failures == 0 else min(1.0, 0.05 * (2 ** min(failures, 4)))
        await asyncio.sleep(delay)


def _make_service(settings: Settings, clock: Callable[[], float] | None) -> RobotService:
    mapping = settings.load_mapping()
    takeover = settings.load_takeover()
    store = EventStore(settings.db_path)
    adapter = (
        MockRobotAdapter(mapping, clock=clock, takeover=takeover)
        if settings.mode is Mode.MOCK
        else HardwareAdapter(
            mapping,
            clock=clock,
            gateway_url=settings.gateway_url,
            gateway_token=settings.gateway_token,
            camera_gateway_url=settings.camera_gateway_url,
            camera_gateway_token=settings.camera_gateway_token,
            motion_enabled=settings.hardware_motion_enabled,
            supervised=settings.supervised_motion,
            motion_scope=settings.motion_scope,
            takeover=takeover,
            legacy_motion=settings.legacy_motion_enabled,
        )
    )
    return RobotService(
        settings, mapping, adapter, store, clock=clock, takeover=takeover
    )


def create_app(
    settings: Settings | None = None,
    *,
    mode: str | None = None,
    db_path: str | None = None,
    clock: Callable[[], float] | None = None,
    serve_frontend: bool = True,
    cors: bool = True,
) -> FastAPI:
    resolved = settings or Settings.from_env(mode=mode, db_path=db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        service = _make_service(resolved, clock)
        # The replay route must know whether the operator-side capture service
        # is connected: both write can_follower1, so a replay while capturing is
        # refused. The client is HTTP-only and loopback-checked at construction.
        capture_clients = [app.state.capture, *app.state.capture_targets.values()]
        capture_clients = [client for client in capture_clients if client is not None]
        service.capture = CaptureGroup(capture_clients) if app.state.capture_targets else app.state.capture
        service.capture_target_ids = frozenset(app.state.capture_targets)
        app.state.service = service
        ticker = asyncio.create_task(_ticker(service))
        try:
            yield
        finally:
            ticker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await ticker
            service.close()

    app = FastAPI(
        title="JCHENG Studio",
        version=__version__,
        description=(
            "JCHENG Studio（L4 操作员控制台）：只转发经准入的系统意图与目标明确的"
            "系统停止请求；legacy 运动下发已退役，mock 模式不连接真实 system。"
        ),
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.state.clock = clock
    # Operator-side capture service: HTTP only, loopback + token. Construction
    # validates the loopback rule; a bad URL is a configuration error.
    app.state.capture = (
        CaptureWebClient(
            resolved.capture_url,
            token=resolved.capture_token,
            timeout_s=resolved.capture_timeout_s,
        )
        if resolved.capture_url
        else None
    )

    if resolved.device_id == "agilex.piper-x":
        app.state.capture_targets = configured_targets(resolved.capture_timeout_s)
    elif resolved.device_id == "rokae.ar5":
        app.state.capture_targets = configured_targets(resolved.capture_timeout_s, targets=("titan-agx",))
    else:
        app.state.capture_targets = {}
    # Explicit Settings values win; an unset field falls back to the process
    # environment (tests and router children build Settings before env setup).
    piper_observer_url = resolved.piper_observer_url or (
        os.getenv("JCHENG_PIPER_OBSERVER_URL") or ""
    ).strip() or None
    app.state.piper_observer = (
        PiperObserverClient(piper_observer_url) if piper_observer_url else None
    )
    nrp_url = resolved.agx_nrp_url or (os.getenv("JCHENG_AGX_NRP_URL") or "").strip() or None
    operator_url = resolved.agx_nrp_operator_url or (
        os.getenv("JCHENG_AGX_NRP_OPERATOR_URL") or ""
    ).strip() or None
    control_enabled = resolved.agx_control_enabled or os.getenv(
        "JCHENG_AGX_CONTROL_ENABLED"
    ) == "1"
    app.state.agx_workbench = AgxWorkbenchClient(
        operator_url, control_enabled=control_enabled,
    ) if operator_url else None
    app.state.agx_nrp = AgxNrpClient(nrp_url, operator_url=operator_url) if nrp_url else None
    operator_api_url = resolved.agx_operator_api_url or (
        os.getenv("JCHENG_AGX_OPERATOR_API_URL") or ""
    ).strip() or None
    app.state.agx_operator = AgxOperatorClient(operator_api_url) if operator_api_url else None

    if cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[
                "http://127.0.0.1:5173",
                "http://localhost:5173",
            ],
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=[
                "Content-Type", "Idempotency-Key", "X-Armpi-Token",
                "X-ERCS-UI-SESSION", "X-ERCS-AUTH-SESSION",
            ],
        )

    sessions = SessionStore()
    throttle = LoginThrottle()
    app.state.auth_sessions = sessions
    app.state.login_throttle = throttle
    auth_routes(app)
    app.add_middleware(
        AuthMiddleware,
        token=resolved.api_token,
        sessions=sessions,
        allowed_origins=resolved.allowed_origins,
    )

    app.include_router(router)
    app.include_router(agx_workbench_router, prefix="/api")
    install_exception_handlers(app)

    dist = resolved.frontend_dist
    if serve_frontend and (dist / "index.html").is_file():
        app.mount("/", SPAStaticFiles(directory=str(dist), html=True), name="frontend")

    return app


def main() -> None:  # pragma: no cover - process entry point
    import uvicorn

    settings = Settings.from_env()
    uvicorn.run(
        create_app(settings),
        host=settings.bind_host,
        port=settings.port,
        log_level=settings.log_level,
    )


if __name__ == "__main__":  # pragma: no cover
    main()
