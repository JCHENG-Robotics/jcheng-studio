"""Same-origin bridge to the local PiPER X / DexHand control service."""
import json
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import Response

from .errors import ServiceError

READ = {"state": "/api/state", "status": "/api/motion/status"}
ACTIONS = frozenset({"connect", "arm", "prepare", "execute", "stop"})
CAMERAS = frozenset({"rgb", "depth", "ir", "usb"})


def register_workstation(app: FastAPI, port: int | None) -> None:
    """Register only device-scoped operations, never a generic proxy."""
    prefix = "/api/router/workstation"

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
            raise ServiceError("WORKSTATION_OFFLINE", "本机工作站无响应，请核对状态再操作", status_code=503) from exc
        finally:
            connection.close()

    @app.get(prefix + "/frame/{camera}")
    def frame(camera: str) -> Response:
        if camera not in CAMERAS:
            raise ServiceError("WORKSTATION_CAMERA", "未知相机", status_code=404)
        return forward("/frame/" + camera)

    @app.get(prefix + "/depth")
    def depth(x: int, y: int) -> Response:
        return forward("/api/depth?" + urlencode({"x": x, "y": y}))

    @app.get(prefix + "/{resource}")
    def inspect(resource: str, request: Request) -> Response:
        if resource not in READ:
            raise ServiceError("WORKSTATION_RESOURCE", "未知工作站资源", status_code=404)
        response = forward(READ[resource])
        if resource == "status" and response.status_code == 200 and request.url.hostname not in {"127.0.0.1", "localhost"}:
            payload = json.loads(response.body)
            payload.update(ready=False, mode_switch=False, arm_available=False, remote_read_only=True,
                           reason="局域网入口提供实时状态和仿真。实机控制请在工位本机操作。")
            response = Response(json.dumps(payload, ensure_ascii=False), media_type="application/json",
                                headers={"Cache-Control": "no-store"})
        return response

    @app.post(prefix + "/{action}")
    def command(action: str, payload: dict, request: Request) -> Response:

        if action not in ACTIONS:
            raise ServiceError("WORKSTATION_ACTION", "未知工作站动作", status_code=404)
        # The browser must issue commands from Studio's own origin.
        if (request.url.hostname not in {"127.0.0.1", "localhost"}
                or request.headers.get("origin") != str(request.base_url).rstrip("/")):
            raise ServiceError("WORKSTATION_ORIGIN", "操作须来自 Studio 同源页面", status_code=403)
        body = json.dumps(payload, allow_nan=False).encode()
        if len(body) > 4096:
            raise ServiceError("WORKSTATION_PAYLOAD", "工作站请求过长", status_code=413)
        return forward("/api/motion/" + action, body)
