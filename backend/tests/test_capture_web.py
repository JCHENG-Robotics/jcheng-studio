"""Capture-service client and route tests against a mock HTTP server.

The Studio never opens a camera or a CAN device; these tests assert that the
only traffic is HTTP to the operator-side service, that the shared token is
sent server-side, and that episode edits/deletes and conversion are relayed.
"""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.adapters.capture_web import CaptureWebClient, CaptureWebError, episode_revision
from app.config import Settings
from app.main import create_app

TOKEN = "test-capture-token"


class _CaptureHandler(BaseHTTPRequestHandler):
    server_version = "MockCapture/1.0"

    def log_message(self, *args: object) -> None:  # keep pytest output clean
        return

    def _auth(self) -> bool:
        return self.headers.get("X-Piper-Token") == TOKEN

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self, body: dict | None = None) -> None:
        self.server.requests.append(  # type: ignore[attr-defined]
            {
                "method": self.command, "path": self.path, "body": body,
                "revision": self.headers.get("If-Match"),
            }
        )

    def _handle(self, method: str) -> None:
        if not self._auth():
            self._send(401, {"ok": False, "error": "bad token"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        self._record(body)
        path = urlsplit(self.path).path
        if method == "GET" and path == "/api/status":
            if self.server.legacy:  # type: ignore[attr-defined]
                self._send(200, {
                    "connected": True,
                    "mode": self.server.mode,
                    "episode_index": 1,
                    "episodes": [{"index": 0, "task": "托盘插入", "frames": 45, "seconds": 1.5}],
                    "preview_enabled": False,
                    "loop_hz": 30.0,
                })
                return
            self._send(
                200,
                {
                    "ok": True,
                    "connected": True,
                    "mode": self.server.mode,
                    "dataset": "/tmp/ds",
                    "episodes": 2,
                    "conversion": {"state": "idle"},
                },
            )
            return
        if method == "GET" and path == "/api/tasks":
            self._send(200, {"tasks": ["矿石分拣", "整理桌面"]})
            return
        if method == "GET" and path == "/api/episodes":
            if self.server.legacy:  # type: ignore[attr-defined]
                self._send(404, {"error": "No separate episode API"})
                return
            episodes = getattr(self.server, "episodes", None) or [
                {"index": 0, "task": "矿石分拣", "frames": 600, "excluded": False},
                {"index": 1, "task": "矿石分拣", "frames": 600, "excluded": True},
            ]
            self._send(200, {"ok": True, "episodes": episodes})
            return
        if method == "PATCH" and path.startswith("/api/episodes/"):
            index = int(path.rsplit("/", 1)[-1])
            self._send(200, {"ok": True, "episode": {"index": index, **(body or {})}})
            return
        if method == "DELETE" and path.startswith("/api/episodes/"):
            index = int(path.rsplit("/", 1)[-1])
            self._send(200, {"ok": True, "deleted": index, "remaining": 1})
            return
        if method == "POST" and path == "/api/convert":
            self._send(202, {"ok": True, "message": "conversion started"})
            return
        if method == "POST" and path in {
            "/api/connect",
            "/api/disconnect",
            "/api/episode/start",
            "/api/episode/stop",
            "/api/teleop/start",
            "/api/teleop/stop",
            "/api/preview",
            "/api/pause",
            "/api/quit",
        }:
            self._send(200, {"ok": True, "path": path, "body": body})
            return
        self._send(404, {"ok": False, "error": f"unknown {method} {path}"})

    def do_GET(self) -> None:  # noqa: N802
        if urlsplit(self.path).path.startswith("/api/stream/"):
            query = parse_qs(urlsplit(self.path).query)
            supplied = self.headers.get("X-Piper-Token") or (query.get("token") or [""])[0]
            if supplied != TOKEN:
                self._send(401, {"ok": False, "error": "bad token"})
                return
            camera = urlsplit(self.path).path.rsplit("/", 1)[-1]
            self._record()
            payload = f"--frameboundary\r\nContent-Type: image/jpeg\r\n\r\n{camera}\r\n".encode()
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frameboundary")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self._handle("GET")

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")


@pytest.fixture()
def capture_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _CaptureHandler)
    server.requests = []  # type: ignore[attr-defined]
    server.mode = "recording"  # type: ignore[attr-defined]
    server.legacy = False  # type: ignore[attr-defined]
    server.episodes = None  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _settings(server: ThreadingHTTPServer, *, token: str | None = TOKEN) -> Settings:
    base = Settings.from_env(mode="mock")
    return replace(
        base,
        capture_url=f"http://127.0.0.1:{server.server_address[1]}",
        capture_token=token,
        capture_timeout_s=2.0,
    )


def test_client_forwards_status_tasks_episodes(capture_server) -> None:
    client = CaptureWebClient(
        f"http://127.0.0.1:{capture_server.server_address[1]}", token=TOKEN
    )
    assert client.status()["connected"] is True
    assert client.tasks()["tasks"] == ["矿石分拣", "整理桌面"]
    episodes = client.episodes()["episodes"]
    assert [item["index"] for item in episodes] == [0, 1]
    assert all(item["method"] == "GET" for item in capture_server.requests)


def test_client_episode_edits_and_convert(capture_server) -> None:
    client = CaptureWebClient(
        f"http://127.0.0.1:{capture_server.server_address[1]}", token=TOKEN
    )
    patched = client.patch_episode(1, task="整理桌面", excluded=True)
    assert patched["episode"]["task"] == "整理桌面"
    deleted = client.delete_episode(1)
    assert deleted["deleted"] == 1
    converted = client.convert()
    assert converted["ok"] is True
    assert capture_server.requests[0]["body"] == {"task": "整理桌面", "excluded": True}
    assert capture_server.requests[1]["method"] == "DELETE"


def test_routes_relay_and_require_configuration(capture_server) -> None:
    app = create_app(settings=_settings(capture_server))
    with TestClient(app) as client:
        status = client.get("/api/capture/status")
        assert status.status_code == 200
        assert status.json()["mode"] == "recording"
        assert client.get("/api/capture/tasks").json()["tasks"]
        episodes = client.get("/api/capture/episodes").json()["episodes"]
        assert len(episodes) == 2
        revision = episodes[1]["revision"]
        assert revision.startswith("sha256:")
        patched = client.patch(
            "/api/capture/episodes/1", json={"task": "整理桌面", "excluded": True},
            headers={"If-Match": revision},
        )
        assert patched.status_code == 200
        deleted = client.delete(
            "/api/capture/episodes/1", headers={"If-Match": revision}
        )
        assert deleted.json()["deleted"] == 1
        assert [request["revision"] for request in capture_server.requests
                if request["method"] in {"PATCH", "DELETE"}] == [
            revision, revision,
        ]
        assert client.post("/api/capture/convert").status_code == 200
        started = client.post(
            "/api/capture/episode/start", json={"task": "矿石分拣"}
        )
        assert started.json()["ok"] is True
        stopped = client.post("/api/capture/episode/stop", json={"save": False})
        assert stopped.json()["body"] == {"save": False}
        assert client.post("/api/capture/connect").json()["ok"] is True
        assert client.post("/api/capture/disconnect").json()["ok"] is True

    app = create_app(settings=replace(Settings.from_env(mode="mock"), capture_url=None))
    with TestClient(app) as client:
        response = client.get("/api/capture/status")
        assert response.status_code == 503
        assert "JCHENG_CAPTURE_URL" in response.json()["error"]["message"]


def test_episode_mutations_require_the_current_revision(capture_server) -> None:
    app = create_app(settings=_settings(capture_server))
    with TestClient(app) as client:
        episodes = client.get("/api/capture/episodes").json()["episodes"]
        revision = episodes[1]["revision"]

        missing = client.patch(
            "/api/capture/episodes/1", json={"note": "missing revision"}
        )
        assert missing.status_code == 428
        assert missing.json()["error"]["code"] == "CAPTURE_EPISODE_REVISION_REQUIRED"

        stale = client.patch(
            "/api/capture/episodes/1",
            json={"note": "stale"},
            headers={"If-Match": "sha256:" + "0" * 64},
        )
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "CAPTURE_EPISODE_CHANGED"
        assert not any(r["method"] == "PATCH" for r in capture_server.requests)

        # A list renumbering/change between selection and save is refused
        # before any upstream write.
        capture_server.episodes = [  # type: ignore[attr-defined]
            {"index": 0, "task": "矿石分拣", "frames": 600, "excluded": False},
            {"index": 1, "task": "其他任务", "frames": 601, "excluded": True},
        ]
        changed = client.delete("/api/capture/episodes/1", headers={"If-Match": revision})
        assert changed.status_code == 409
        assert changed.json()["error"]["code"] == "CAPTURE_EPISODE_CHANGED"
        assert not any(r["method"] == "DELETE" for r in capture_server.requests)

        fresh = client.get("/api/capture/episodes").json()["episodes"][1]["revision"]
        assert fresh != revision
        saved = client.patch(
            "/api/capture/episodes/1",
            json={"note": "current"},
            headers={"If-Match": fresh},
        )
        assert saved.status_code == 200


def test_route_streams_upstream_bytes(capture_server) -> None:
    app = create_app(settings=_settings(capture_server))
    with TestClient(app) as client:
        response = client.get("/api/capture/stream/top")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("multipart/x-mixed-replace")
        assert b"top" in response.content


def test_non_loopback_capture_url_rejected() -> None:
    with pytest.raises(ValueError):
        create_app(
            settings=replace(
                Settings.from_env(mode="mock"),
                capture_url="http://192.168.5.31:8080",
            )
        )


def test_upstream_client_error_maps_to_400(capture_server) -> None:
    client = CaptureWebClient(
        f"http://127.0.0.1:{capture_server.server_address[1]}", token="wrong-token"
    )
    with pytest.raises(CaptureWebError) as excinfo:
        client.status()
    assert excinfo.value.status == 401


def test_legacy_status_and_episode_read_only_fallback(capture_server) -> None:
    capture_server.legacy = True
    with TestClient(create_app(settings=_settings(capture_server))) as client:
        status = client.get("/api/capture/status").json()
        assert status["ok"] is True
        assert status["episode_count"] == 1
        assert status["preview_enabled"] is False
        assert status["loop_hz"] == 30.0
        assert client.get("/api/capture/episodes").status_code == 400
        assert client.get("/api/capture/episodes?allow_legacy_status=true").json() == {
            "ok": True,
            "editable": False,
            "episodes": [
                {
                    "index": 0,
                    "task": "托盘插入",
                    "frames": 45,
                    "duration_s": 1.5,
                    "revision": episode_revision(
                        {"index": 0, "task": "托盘插入", "frames": 45, "duration_s": 1.5}
                    ),
                }
            ],
        }


def test_routes_guard_quit_and_relay_preview_and_pause(capture_server) -> None:
    with TestClient(create_app(settings=_settings(capture_server))) as client:
        assert client.post("/api/capture/preview", json={"enabled": "false"}).status_code == 422
        assert client.post("/api/capture/preview", json={"enabled": False}).json()["body"] == {"enabled": False}
        assert client.post("/api/capture/pause").json()["path"] == "/api/pause"
        for mode in ("recording", "teleop", "saving", "finalizing"):
            capture_server.mode = mode
            response = client.post("/api/capture/quit")
            assert response.json()["error"]["details"]["upstream_status"] == 409
        assert not any(r["path"] == "/api/quit" for r in capture_server.requests)
        capture_server.mode = "converted"
        assert client.post("/api/capture/quit").json()["path"] == "/api/quit"


def test_capture_target_pins_status_commands_and_video(capture_server, monkeypatch) -> None:
    url = f"http://127.0.0.1:{capture_server.server_address[1]}"
    monkeypatch.setenv("JCHENG_CAPTURE_THOR_URL", url)
    monkeypatch.setenv("JCHENG_CAPTURE_THOR_TOKEN", TOKEN)
    settings = replace(_settings(capture_server, token="wrong-token"), device_id="agilex.piper-x")
    with TestClient(create_app(settings=settings)) as client:
        assert client.get("/api/capture/status").status_code == 400
        assert client.get("/api/capture/status?target=orin-ckw").status_code == 503
        assert client.get("/api/capture/status?target=thor").json()["connected"] is True
        assert client.post("/api/capture/episode/start?target=thor", json={"task": "test"}).status_code == 200
        assert b"top" in client.get("/api/capture/stream/top?target=thor").content
        assert client.post("/api/capture/connect?target=titan-agx").status_code == 503
        assert client.post("/api/capture/connect?target=unknown").status_code == 404
        assert [item["path"] for item in capture_server.requests if item["method"] == "POST"] == [
            "/api/episode/start"
        ]
