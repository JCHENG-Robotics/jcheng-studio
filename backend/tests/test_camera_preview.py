"""Independent camera preview client tests.

The Studio only relays HTTP to the operator-side preview service; it never opens
a camera. These tests assert the loopback rule, the token header and the status
payload.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.adapters.camera_preview import CameraPreviewClient, CameraPreviewError

TOKEN = "test-preview-token"


class _PreviewHandler(BaseHTTPRequestHandler):
    server_version = "MockPreview/1.0"

    def log_message(self, *args: object) -> None:  # keep pytest output clean
        return

    def do_GET(self) -> None:  # noqa: N802 - stdlib
        if self.headers.get("X-Piper-Token") != TOKEN:
            self.send_response(401)
            self.end_headers()
            return
        if self.path == "/api/status":
            body = json.dumps(
                {
                    "ok": True,
                    "cameras": {
                        "top": {"available": True, "node": "/dev/video2", "error": None},
                        "left_wrist": {"available": False, "node": None, "error": "busy"},
                    },
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()


@pytest.fixture()
def server() -> str:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _PreviewHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_status_reports_per_camera_availability(server: str) -> None:
    client = CameraPreviewClient(server, token=TOKEN)
    payload = client.status()
    assert payload["cameras"]["top"]["available"] is True
    assert payload["cameras"]["left_wrist"]["available"] is False


def test_bad_token_is_an_error(server: str) -> None:
    client = CameraPreviewClient(server, token="wrong", timeout_s=1.0)
    with pytest.raises(CameraPreviewError):
        client.status()


def test_non_loopback_url_is_rejected() -> None:
    with pytest.raises(ValueError):
        CameraPreviewClient("http://192.168.1.10:8082")
