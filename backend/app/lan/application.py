"""Studio admission at the dedicated lab LAN listener."""

import asyncio
import contextlib
import ipaddress
import os
from pathlib import Path

from starlette.responses import FileResponse, HTMLResponse, JSONResponse

from app.config import Settings
from app.dataset_review.lan_bridge import serve_review
from app.router import create_router_app
from .thor_review import ROOT, create_review, monitor_catalog, read_inputs
from .capture_registry import CaptureRegistry
from .accounts import Accounts

TOKEN = b"x-armpi-token"


def listeners():
    loopback = ("127.0.0.1", int(os.environ.get("STUDIO_LAN_LOOPBACK_PORT", "18806")))
    addresses = [loopback]
    for endpoint in os.environ["STUDIO_LAN_HOST"].split(","):
        host, port = endpoint.strip().split(":")
        addresses.append((str(ipaddress.IPv4Address(host)), int(port)))
    return tuple(dict.fromkeys(addresses))


def create_app():
    settings = Settings.from_env()
    accounts = Accounts(Path(os.environ["STUDIO_LAN_ACCOUNTS"])) if "STUDIO_LAN_ACCOUNTS" in os.environ else None
    studio = create_router_app(settings)
    lab = ipaddress.ip_network(os.environ["STUDIO_LAN_SUBNET"])
    addresses = listeners()
    loopback_address = addresses[0]
    token = os.environ["JCHENG_STUDIO_BACKEND_TOKEN"].encode("ascii")
    if not token:
        raise ValueError("JCHENG_STUDIO_BACKEND_TOKEN must not be empty")
    compatibility = Path(__file__).resolve().parents[3] / "tools/studio/lan_navigation.js"
    registry = CaptureRegistry(ROOT / "capture-registry.sqlite3", studio.state.capture_targets, read_inputs)
    review = create_review(registry)
    review_assets = settings.frontend_dist / "qc-preview"
    index = (settings.frontend_dist / "index.html").read_text()
    index = index.replace("</head>", '<script src="/_studio-lan/browser.js"></script>\n</head>', 1)
    no_cache = {"Cache-Control": "no-store, must-revalidate"}

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            monitor = asyncio.create_task(monitor_catalog())
            registration = asyncio.create_task(registry.monitor())
            try:
                await studio(scope, receive, send)
            finally:
                registration.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await registration
                monitor.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await monitor
            return
        if scope["type"] not in ("http", "websocket"):
            await studio(scope, receive, send)
            return
        headers = dict(scope["headers"])
        try:
            peer = ipaddress.ip_address(scope["client"][0])
            loopback = scope["server"] == loopback_address
            address, port = scope["server"]
            allowed_host = f"{address}:{port}".encode("ascii")
            local_client = peer.is_loopback if loopback else peer in lab and scope["server"] in addresses
        except (KeyError, TypeError, ValueError):
            local_client = False
            allowed_host = b""
        origin = b"http://" + allowed_host
        if (not local_client or headers.get(b"host") != allowed_host
                or headers.get(b"origin", origin) != origin
                or headers.get(b"sec-fetch-site") == b"cross-site"):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                await JSONResponse({"detail": "Studio 仅接受实验室局域网访问"}, status_code=403)(
                    scope, receive, send
                )
            return
        if accounts and not loopback:
            return await accounts.admit(scope, receive, send, dispatch)
        return await dispatch(scope, receive, send)

    async def dispatch(scope, receive, send):
        loopback = scope["server"] == loopback_address
        if scope["type"] == "http" and not loopback and await serve_review(scope, receive, send, assets=review_assets):
            return
        if scope["type"] == "http" and scope["method"] in ("GET", "HEAD"):
            if scope["path"] in {"/", "/data-review", "/data-review/ckw", "/capture-workbench"}:
                await HTMLResponse(index if scope["method"] == "GET" else "", headers=no_cache)(scope, receive, send)
                return
            if scope["path"] == "/_studio-lan/browser.js":
                await FileResponse(compatibility, media_type="text/javascript", headers=no_cache)(scope, receive, send)
                return
            if await review(scope, receive, send):
                return
        scoped = dict(scope, headers=[(key, value) for key, value in scope["headers"] if key != TOKEN]
                      + [(TOKEN, token)])
        await studio(scoped, receive, send)

    return app
