import json
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.router import create_router_app


def test_workstation_move_requires_page_lease_and_keeps_station_validation(settings, clock, monkeypatch):
    monkeypatch.setenv("JCHENG_WORKSTATION_PORT", "8792")
    calls = []
    replies = {
        "/api/motion/connect": {"mode": "CAN", "safety": {"state": "ARMED_IDLE"}},
        "/api/motion/prepare": {"token": "station-preview"},
        "/api/motion/execute": {"result": {"outcome": "completed"}},
        "/api/motion/stop": {"ok": True},
    }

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

    monkeypatch.setattr("app.workstation.HTTPConnection", Station)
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
