"""Expose only the shared review surface through Studio's LAN admission layer."""

from pathlib import Path
from urllib.parse import parse_qs, urlencode
import re

import httpx
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse


PORT = 4178
PREFIX = "/review-workbench/"
ASSET = re.compile(r"/review-workbench/assets/qc-preview-[A-Za-z0-9_-]+\.(?:js|css)")
API = PREFIX + "api/shared-qc/"
GET = {"capabilities", "state", "detail", "media", "download", "frame", "frame-media", "admission-source"}
POST = {"login", "logout", "action"}


def static_entry(path):
    """The shared review shell: bare prefix or shared.html, plus hashed assets."""
    return path in (PREFIX, PREFIX + "shared.html") or bool(ASSET.fullmatch(path))


def upstream_path(path):
    """Map the bare prefix to the HTML entry the sidecar serves."""
    return PREFIX + "shared.html" if path == PREFIX else path


async def serve_review(scope, receive, send, *, assets: Path | None = None):
    path = scope["path"]
    if not path.startswith(PREFIX):
        return False
    method = scope["method"]
    operation = path.removeprefix(API) if path.startswith(API) else ""
    static = static_entry(path)
    is_blob = operation in {"media", "download", "frame-media"}
    allowed = (method == "GET" and (static or operation in GET)
               or method == "HEAD" and static or method == "POST" and operation in POST)
    if not allowed:
        await JSONResponse({"error": "工作台路由不存在"}, status_code=404)(scope, receive, send)
        return True
    if assets is not None and path in (PREFIX, PREFIX + "shared.html"):
        # Old LAN bookmarks open Studio. Do not forward arbitrary query parameters.
        query = parse_qs(scope.get("query_string", b"").decode("ascii", "replace"))
        params = {key: query[key][0] for key in ("view", "tab", "dataset", "revision", "gallery", "batch", "episode") if key in query}
        if not {"view", "tab", "batch"}.intersection(params):
            params["view"] = "home"
        await RedirectResponse("/#/data-review?" + urlencode(params), status_code=307,
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
        return True
    if assets is not None and ASSET.fullmatch(path):
        asset = assets / path.removeprefix(PREFIX)
        if asset.is_file():
            cache = "public, max-age=31536000, immutable" if ASSET.fullmatch(path) else "no-cache"
            await FileResponse(asset, headers={"Cache-Control": cache})(scope, receive, send)
            return True
    headers = dict(scope["headers"])
    if method == "POST" and headers.get(b"origin") != b"http://" + headers[b"host"]:
        await JSONResponse({"error": "请从 Studio 工作台提交"}, status_code=403)(scope, receive, send)
        return True
    body = bytearray()
    if method == "POST":
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return True
            body.extend(message.get("body", b""))
            if len(body) > 16384:
                await JSONResponse({"error": "请求大小无效"}, status_code=413)(scope, receive, send)
                return True
            if not message.get("more_body"):
                break
    passed = [(key, value) for key, value in headers.items()
              if key in {b"content-type", b"cookie", b"x-studio-qc-tab", b"range"}]
    passed.append((b"host", f"studio-qc-bridge:{PORT}".encode()))
    url = httpx.URL(f"http://127.0.0.1:{PORT}{upstream_path(path)}").copy_with(
        query=scope["query_string"])
    started = False
    try:
        async with httpx.AsyncClient(timeout=78 if is_blob else 15, trust_env=False) as client:
            async with client.stream(method, url, headers=passed, content=bytes(body)) as upstream:
                response = StreamingResponse(upstream.aiter_raw(), status_code=upstream.status_code)
                response.raw_headers = [
                    (key.lower(), value) for key, value in upstream.headers.raw if key.lower() in
                    {b"content-type", b"content-length", b"content-range", b"accept-ranges",
                     b"cache-control", b"content-disposition", b"set-cookie", b"last-modified"}
                ]
                started = True
                await response(scope, receive, send)
    except httpx.RequestError:
        if started:
            raise
        await JSONResponse({"error": "Studio 质检服务暂时不可用"}, status_code=503)(scope, receive, send)
    return True
