import json
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.workstation as workstation_module
from app.router import create_router_app


def make_station(calls, replies):
    class Upstream:
        status = 200

        def __init__(self, payload):
            self.payload = payload
            self.headers = self

        def get_content_type(self):
            return "application/json"

        def read(self, size):
            return json.dumps(self.payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    class Station:
        def __init__(self, host, port, timeout):
            assert (host, port) == ("127.0.0.1", 8792)

        def request(self, method, path, body, headers):
            calls.append((path, json.loads(body) if body else None))
            self.path = path

        def getresponse(self):
            return Upstream(replies[self.path])

        def close(self):
            pass

    return Station


class AllowAuthority:
    def __init__(self):
        self.calls = []

    def authorize(self, action, payload=None):
        self.calls.append((action, payload))
        return True


class DenyAuthority:
    def __init__(self):
        self.calls = []

    def authorize(self, action, payload=None):
        self.calls.append((action, payload))
        return False


def test_workstation_actuation_fails_closed_without_system_authority(settings, clock, monkeypatch):
    monkeypatch.setenv("JCHENG_WORKSTATION_PORT", "8792")
    calls = []
    replies = {
        "/api/motion/status": {"ready": False, "safety": "IDLE", "limits": [], "read_only": True},
        "/api/motion/stop": {
            "requested": True,
            "accepted": True,
            "outcome": "stop_requested",
            "reason_code": "HOLD_SENT",
            "hardware_stopped": False,
        },
    }
    monkeypatch.setattr("app.workstation.HTTPConnection", make_station(calls, replies))
    app: FastAPI = create_router_app(settings=settings, clock=clock)
    with TestClient(app, base_url="http://127.0.0.1:8034") as client:
        h = {"Origin": "http://127.0.0.1:8034", "X-Workstation-Session": str(uuid4())}

        # Read-only observation stays available without motion authority.
        status = client.get("/api/router/workstation/status", headers=h)
        assert status.status_code == 200
        assert calls == [("/api/motion/status", None)]

        target = {"angles": [0.0] * 6, "duration": 3}
        for action, body in (("move", target), ("connect", {"confirmed": True})):
            reply = client.post("/api/router/workstation/" + action, json=body, headers=h)
            assert reply.status_code == 403
            assert reply.json()["error"]["code"] == "WORKSTATION_AUTHORITY_REQUIRED"
        assert calls == [("/api/motion/status", None)]

        # The safety stop proxy remains reachable and is never dropped.
        stopped = client.post("/api/router/workstation/stop", json={}, headers=h)
        assert stopped.status_code == 200
        assert calls[-1] == ("/api/motion/stop", {})


def test_workstation_denied_authority_blocks_downstream_writes(settings, clock, monkeypatch):
    monkeypatch.setenv("JCHENG_WORKSTATION_PORT", "8792")
    calls = []
    replies = {"/api/motion/stop": {"ok": True}}
    monkeypatch.setattr("app.workstation.HTTPConnection", make_station(calls, replies))
    real_register = workstation_module.register_workstation
    authority = DenyAuthority()
    monkeypatch.setattr(
        "app.router.register_workstation",
        lambda app, port: real_register(app, port, authority=authority),
    )
    app: FastAPI = create_router_app(settings=settings, clock=clock)
    with TestClient(app, base_url="http://127.0.0.1:8034") as client:
        h = {"Origin": "http://127.0.0.1:8034", "X-Workstation-Session": str(uuid4())}
        target = {"angles": [0.0] * 6, "duration": 3}
        reply = client.post("/api/router/workstation/move", json=target, headers=h)
        assert reply.status_code == 403
        assert reply.json()["error"]["code"] == "WORKSTATION_AUTHORITY_DENIED"
        assert calls == []
        assert authority.calls == [("move", target)]


def test_workstation_authorized_move_requires_page_lease_and_keeps_station_validation(
        settings, clock, monkeypatch):
    monkeypatch.setenv("JCHENG_WORKSTATION_PORT", "8792")
    calls = []
    replies = {
        "/api/motion/connect": {"mode": "CAN", "safety": {"state": "ARMED_IDLE"}},
        "/api/motion/prepare": {"token": "station-preview"},
        "/api/motion/execute": {"result": {"outcome": "completed"}},
        "/api/motion/stop": {"ok": True},
    }
    monkeypatch.setattr("app.workstation.HTTPConnection", make_station(calls, replies))
    real_register = workstation_module.register_workstation
    authority = AllowAuthority()
    monkeypatch.setattr(
        "app.router.register_workstation",
        lambda app, port: real_register(app, port, authority=authority),
    )
    app: FastAPI = create_router_app(settings=settings, clock=clock)
    with TestClient(app, base_url="http://127.0.0.1:8034") as client:
        h = {"Origin": "http://127.0.0.1:8034", "X-Workstation-Session": str(uuid4())}

        def send(action, body):
            return client.post("/api/router/workstation/" + action, json=body, headers=h)

        target = {"angles": [0.0] * 6, "duration": 3}
        assert send("move", target).status_code == 409
        assert calls == []
        h["X-Workstation-Lease"] = send("connect", {"confirmed": True}).json()["lease_id"]
        assert calls == [("/api/motion/connect", {"confirmed": True})]
        assert send("move", target).status_code == 200
        assert calls[-2:] == [
            ("/api/motion/prepare", target), ("/api/motion/execute", {"token": "station-preview"}),
        ]
        assert send("release", {}).status_code == 200
        assert send("move", target).status_code == 409
        assert send("stop", {}).status_code == 200
        actions = [action for action, _ in authority.calls if action in {"connect", "move"}]
        assert "connect" in actions and actions.count("move") == 3


def test_workstation_stop_failure_is_not_reported_as_success(settings, clock, monkeypatch):
    monkeypatch.setenv("JCHENG_WORKSTATION_PORT", "8792")
    calls = []
    replies = {
        "/api/motion/stop": {
            "requested": True,
            "accepted": True,
            "outcome": "stop_failed",
            "reason_code": "HOLD_FAILED",
            "hardware_stopped": False,
            "errors": ["arm: bus down"],
        },
    }
    monkeypatch.setattr("app.workstation.HTTPConnection", make_station(calls, replies))
    app: FastAPI = create_router_app(settings=settings, clock=clock)
    with TestClient(app, base_url="http://127.0.0.1:8034") as client:
        h = {"Origin": "http://127.0.0.1:8034", "X-Workstation-Session": str(uuid4())}
        failed = client.post("/api/router/workstation/stop", json={}, headers=h)
        assert failed.status_code == 502
        assert failed.json()["error"]["code"] == "WORKSTATION_STOP_FAILED"
        assert "HOLD_FAILED" in failed.json()["error"]["message"]

        # A legacy upstream that labels a failed hold as "stopped" is still
        # treated as a failure.
        replies["/api/motion/stop"] = {"outcome": "stopped", "reason_code": "HOLD_FAILED"}
        failed = client.post("/api/router/workstation/stop", json={}, headers=h)
        assert failed.status_code == 502
        assert failed.json()["error"]["code"] == "WORKSTATION_STOP_FAILED"
