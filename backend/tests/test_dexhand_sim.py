from uuid import uuid4

from fastapi.testclient import TestClient

from app.router import create_router_app
from app.safety.lease import LeaseManager


def test_dexhand_offline_four_axes_limits_stop_and_expiry(settings, clock, monkeypatch):
    now = 0.0
    monkeypatch.setenv("JCHENG_WORKSTATION_PORT", "8792")
    monkeypatch.setattr("app.dexhand_sim.LeaseManager", lambda: LeaseManager(clock=lambda: now))

    def physical_access(*args, **kwargs):
        raise AssertionError("Offline DexHand operations must never reach a device")

    monkeypatch.setattr("app.workstation.HTTPConnection", physical_access)
    app = create_router_app(settings=settings, clock=clock)
    base = "http://127.0.0.1:8034"
    path = "/api/router/dexhand-sim/"
    with TestClient(app, base_url=base) as client:
        headers = {"Origin": base, "X-Workstation-Session": str(uuid4())}
        other = {"Origin": base, "X-Workstation-Session": str(uuid4())}

        def send(op, data=None, requester=None):
            return client.post(path + op, json=data or {}, headers=requester or headers)

        assert send("position", {"axis": 1, "angle_deg": 1.5}).status_code == 409
        grant = send("connect").json()
        initial_id = grant["lease_id"]
        assert grant["mode"] == "simulation"
        headers["X-Workstation-Lease"] = initial_id
        assert send("connect", requester=other).status_code == 409
        for axis, target in enumerate((1.5, 2.0, 3.0, 100.0), 1):
            assert send("position", {"axis": axis, "angle_deg": target}).status_code == 200
            result = send("current-limit", {"axis": axis, "current_limit_raw": 225 + axis})
            assert result.status_code == 200
            assert result.json()["axes"][axis - 1]["current_limit_raw"] == 225 + axis
        for rejected in ({"axis": 1, "angle_deg": 76}, {"axis": 4, "angle_deg": 1.15}):
            assert send("position", rejected).status_code == 422
        assert send("current-limit", {"axis": 1, "current_limit_raw": -1}).status_code == 422
        assert send("current-limit", {"axis": 1, "current_limit_raw": 100, "grasp_force": 5}).status_code == 422
        moved = client.get(path + "state", headers=headers).json()
        assert [entry["angle_deg"] for entry in moved["axes"]] == [1.5, 2.0, 3.0, 100.0]
        now = 10.0
        assert send("heartbeat").status_code == 200
        stopped = send("stop", requester=other).json()
        assert stopped["stopped"] and not stopped["lease_active"] and stopped["axes"] == moved["axes"]
        assert send("position", {"axis": 1, "angle_deg": 0}).status_code == 409
        grant = send("connect").json()
        assert grant["lease_id"] != initial_id and not grant["stopped"]
        headers["X-Workstation-Lease"] = grant["lease_id"]
        now = 23.0
        assert send("heartbeat").status_code == 409
        assert send("current-limit", {"axis": 4, "current_limit_raw": 100}).status_code == 409
