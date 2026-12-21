"""Same-origin bridge to the local PiPER X / DexHand control service.

Read-only observation and the safety stop proxy are available by default. The
actuation actions (``connect``/``move``) fail closed unless a deployment injects
a System authority gate (``register_workstation(..., authority=...)``); the
local page lease below is only a UI concurrency lock and is never motion
authorization.
"""
import json
from http.client import HTTPConnection, HTTPException
from threading import Lock
from time import sleep
from typing import Any
from uuid import UUID
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import Response

from .errors import ServiceError
from .origin import normalize_origin, origin_matches
from .safety.lease import LeaseConflict, LeaseManager

READ = {"state": "/api/state", "status": "/api/motion/status"}
ACTIONS = frozenset({"connect", "heartbeat", "release", "move", "stop",
                        "pose_save", "pose_delete"})
ACTUATION_ACTIONS = frozenset({"connect", "move"})
TTL_S = 90  # 2026-12-14: the page heartbeats every 10 s; 12 s expired under
# background-tab timer throttling, which forced a re-connect after every move.
GATEWAY_RATE_WINDOW_S = 1.1
CAMERAS = frozenset({"rgb", "depth", "ir", "usb"})


def register_workstation(
    app: FastAPI,
    port: int | None,
    *,
    authority: Any = None,
) -> None:
    """Register only device-scoped operations, never a generic proxy."""
    prefix = "/api/router/workstation"
    leases = LeaseManager()
    operation = Lock()

    def authorize_motion(action: str, payload: dict) -> None:
        """Fail closed unless the injected System authority gate approves."""
        if authority is None:
            raise ServiceError(
                "WORKSTATION_AUTHORITY_REQUIRED",
                "本机工作站尚未接入系统运动权威，当前仅支持只读观测",
                status_code=403,
            )
        try:
            if hasattr(authority, "authorize"):
                allowed = authority.authorize(action, payload)
            elif callable(authority):
                allowed = authority(action, payload)
            else:
                allowed = False
        except Exception as exc:  # noqa: BLE001 - authority failure must deny
            raise ServiceError(
                "WORKSTATION_AUTHORITY_DENIED",
                "系统运动权威校验失败",
                status_code=403,
            ) from exc
        if allowed is not True:
            raise ServiceError(
                "WORKSTATION_AUTHORITY_DENIED",
                "系统运动权威未授权该操作",
                status_code=403,
            )

    def forward(path: str, body: bytes | None = None) -> Response:
        if port is None:
            raise ServiceError("WORKSTATION_DISABLED", "本机抓取工作站未配置", status_code=503)
        connection = HTTPConnection("127.0.0.1", port, timeout=50 if path.endswith("/execute") else 8)
        try:
            connection.request("GET" if body is None else "POST", path, body, {
                "Origin": f"http://127.0.0.1:{port}",
                "Content-Type": "application/json",
            })
            with connection.getresponse() as upstream:
                content_type = upstream.headers.get_content_type()
                if content_type not in {"application/json", "image/jpeg", "text/plain"}:
                    raise ServiceError("WORKSTATION_RESPONSE", "工作站响应格式无效", status_code=502)
                payload = upstream.read(2 * 1024 * 1024 + 1)
                if len(payload) > 2 * 1024 * 1024:
                    raise ServiceError("WORKSTATION_RESPONSE", "工作站响应超长", status_code=502)
                return Response(payload, status_code=upstream.status, media_type=content_type,
                                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        except (OSError, HTTPException) as exc:
            if path.endswith("/execute"):
                # The request may have reached the workstation before the
                # connection failed; never report a motion as "not started".
                raise ServiceError(
                    "WORKSTATION_OUTCOME_UNKNOWN",
                    "本机工作站执行结果未知，请核对状态后再操作",
                    status_code=503,
                ) from exc
            raise ServiceError("WORKSTATION_OFFLINE", "本机工作站无响应，请核对状态再操作", status_code=503) from exc
        finally:
            connection.close()

    @staticmethod
    def _parse_object(body: bytes | str) -> dict:
        try:
            value = json.loads(body)
        except (TypeError, ValueError) as exc:
            raise ServiceError("WORKSTATION_RESPONSE", "工作站响应格式无效", status_code=502) from exc
        if not isinstance(value, dict):
            raise ServiceError("WORKSTATION_RESPONSE", "工作站响应格式无效", status_code=502)
        return value

    @staticmethod
    def _same_origin(request: Request) -> bool:
        origin = normalize_origin(request.headers.get("origin"), allow_ws=False)
        if origin is None:
            return False
        settings = getattr(request.app.state, "settings", None)
        allowed = getattr(settings, "allowed_origins", ()) or ()
        parsed = {normalize_origin(item, allow_ws=False) for item in allowed}
        if origin in parsed:
            return True
        if request.headers.get("sec-fetch-site", "").lower() == "cross-site":
            return False
        return origin_matches(
            request.headers.get("origin"),
            scheme=request.url.scheme,
            host_header=request.headers.get("host", ""),
            allow_ws=False,
        )

    @app.get(prefix + "/frame/{camera}")
    def frame(camera: str) -> Response:
        if camera not in CAMERAS:
            raise ServiceError("WORKSTATION_CAMERA", "未知相机", status_code=404)
        return forward("/frame/" + camera)

    @app.get(prefix + "/depth")
    def depth(x: int, y: int) -> Response:
        return forward("/api/depth?" + urlencode({"x": x, "y": y}))

    @app.get(prefix + "/{resource}")
    def inspect(resource: str) -> Response:
        if resource not in READ:
            raise ServiceError("WORKSTATION_RESOURCE", "未知工作站资源", status_code=404)
        return forward(READ[resource])

    def submit(action: str, payload: dict) -> Response:
        body = json.dumps(payload, allow_nan=False).encode()
        if len(body) > 4096:
            raise ServiceError("WORKSTATION_PAYLOAD", "工作站请求过长", status_code=413)
        return forward("/api/motion/" + action, body)

    def stop_failure(response: Response) -> str | None:
        """Never report a failed stop as success."""
        if response.status_code != 200:
            return f"HTTP {response.status_code}"
        try:
            payload = json.loads(response.body)
        except (TypeError, ValueError):
            return "工作站停止响应格式无效"
        if not isinstance(payload, dict):
            return "工作站停止响应格式无效"
        outcome = payload.get("outcome")
        reason = payload.get("reason_code")
        if payload.get("accepted") is False or outcome in {"stop_failed", "failed", "rejected"}:
            return f"{outcome or 'failed'}: {reason or ''}".strip(": ")
        if reason == "HOLD_FAILED":
            return f"{outcome or 'failed'}: {reason}"
        return None

    @app.post(prefix + "/{action}", response_model=None)
    def command(action: str, payload: dict, request: Request) -> Response | dict:
        if action not in ACTIONS:
            raise ServiceError("WORKSTATION_ACTION", "未知工作站动作", status_code=404)
        # The loopback-only requirement was removed on 2026-12-14 so the page
        # also works from the lab LAN addresses. The same-origin check stays
        # and shares the normalised Origin/allowlist rules of the Studio auth
        # layer (default ports and reverse proxies compare correctly).
        if not _same_origin(request):
            raise ServiceError("WORKSTATION_ORIGIN", "操作须来自 Studio 同源页面", status_code=403)
        if action in ACTUATION_ACTIONS:
            authorize_motion(action, payload)
        if action == "stop":
            response = submit("stop", {})
            failure = stop_failure(response)
            if failure is not None:
                raise ServiceError(
                    "WORKSTATION_STOP_FAILED",
                    f"工作站停止失败：{failure}",
                    status_code=502,
                )
            return response
        if action in {"pose_save", "pose_delete"}:
            # Shared pose presets: a loopback JSON store, no lease needed.
            return submit(action, payload)
        try:
            session = str(UUID(request.headers.get("x-workstation-session", "")))
        except ValueError as exc:
            raise ServiceError("WORKSTATION_SESSION", "缺少工作站页面会话", status_code=403) from exc
        lease_id = request.headers.get("x-workstation-lease", "")
        if action == "heartbeat":
            if not leases.heartbeat(lease_id, session).ok:
                raise ServiceError("WORKSTATION_LEASE", "租约已失效，请重新连接", status_code=409)
            return {"ok": True}
        if not operation.acquire(blocking=False):
            raise ServiceError("WORKSTATION_BUSY", "工作站正在处理关节请求", status_code=409)
        try:
            if action == "connect":
                if payload != {"confirmed": True}:
                    raise ServiceError("WORKSTATION_CONFIRM", "请先确认现场条件", status_code=422)
                try:
                    lease = leases.acquire(session, TTL_S)
                except LeaseConflict as exc:
                    raise ServiceError("WORKSTATION_LEASE", "另一个页面持有操控租约", status_code=409) from exc
                try:
                    connected = submit("connect", {"confirmed": True})
                    if connected.status_code != 200:
                        leases.release(lease.lease_id, session)
                        return connected
                    receipt = _parse_object(connected.body)
                    if receipt.get("mode") != "CAN":
                        raise ServiceError("WORKSTATION_MODE", "未确认 CAN 模式", status_code=409)
                    if (receipt.get("safety") or {}).get("state") != "ARMED_IDLE":
                        raise ServiceError("WORKSTATION_SAFETY", "安全网关未确认已准入", status_code=409)
                    if not leases.heartbeat(lease.lease_id, session).ok:
                        raise ServiceError("WORKSTATION_LEASE", "连接超时，请重新连接", status_code=409)
                    return {"lease_id": lease.lease_id, "mode": "CAN"}
                except Exception:
                    leases.release(lease.lease_id, session)
                    raise
            if not leases.check(lease_id, session).ok:
                raise ServiceError("WORKSTATION_LEASE", "请先连接设备并取得操控租约", status_code=409)
            if action == "release":
                leases.release(lease_id, session)
                return {"ok": True}
            preview = submit("prepare", payload)
            if preview.status_code != 200:
                return preview
            token = _parse_object(preview.body).get("token")
            # Validation and execution each acquire a native lease and make
            # fresh safety checks. Keep their bursts in separate gateway windows.
            sleep(GATEWAY_RATE_WINDOW_S)
            if not token or not leases.check(lease_id, session).ok:
                raise ServiceError("WORKSTATION_LEASE", "校验或租约已失效", status_code=409)
            return submit("execute", {"token": token})
        finally:
            operation.release()
