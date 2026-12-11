from uuid import uuid4

from fastapi.testclient import TestClient

from app.adapters.agx_workbench import AgxAction, AgxWorkbenchClient
from app.router import create_router_app


def test_agx_commands_require_same_origin_and_verified_local_owner(settings, clock, monkeypatch):
    monkeypatch.setenv("JCHENG_AGX_NRP_OPERATOR_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("JCHENG_AGX_CONTROL_ENABLED", "1")
    app = create_router_app(settings=settings, clock=clock, initial_device="rokae.ar5")
    calls = []
    owner = False

    def native(self, path, ui, data=None):
        if path == "control/auth/status":
            return 200, {"ok": True, "auth": {
                "local_owner": owner, "session": {"owner": owner, "authenticated": owner},
            }}
        calls.append((path, ui, data))
        return 200, {"ok": True}

    monkeypatch.setattr(AgxWorkbenchClient, "_request", native)
    with TestClient(app, base_url="http://127.0.0.1:8034", client=("127.0.0.1", 50000)) as client:
        context = client.get("/api/consoles").json()["context"]
        page_id = str(uuid4())
        headers = {
            "Origin": "http://127.0.0.1:8034",
            "X-Studio-Device": "rokae.ar5",
            "X-Studio-Context": context,
            "X-ERCS-UI-SESSION": page_id,
        }

        def send(action: AgxAction, body: dict):
            return client.post(f"/api/agx/workbench/actions/{action.value}", headers=headers, json=body)

        target = {"side": "left", "joints_deg": [0] * 7}
        assert send(AgxAction.ARM, target).json()["error"]["code"] == "AGX_LOCAL_OWNER_REQUIRED"
        owner = True
        headers["Origin"] = "https://foreign.example"
        assert send(AgxAction.ARM, target).json()["error"]["code"] == "AGX_LOCAL_ORIGIN_REQUIRED"
        assert not calls
        headers["Origin"] = "http://127.0.0.1:8034"
        assert send(AgxAction.ARM, {"side": "left", "joints_deg": [0]}).status_code == 422
        assert send(AgxAction.CLAIM, {}).json()["ok"]
        assert send(AgxAction.ARM, target).json()["ok"]
        assert calls[-1] == ("control/arm/set", page_id, target)
        assert send(AgxAction.RELEASE, {}).json()["ok"]
        headers["X-Studio-Context"] = "stale-context"
        assert send(AgxAction.ARM, target).status_code == 409
        assert calls[-1][0] == "control/lease/release"


def test_switching_away_is_blocked_by_native_agx_lease(settings, clock, monkeypatch):
    monkeypatch.setenv("JCHENG_AGX_NRP_OPERATOR_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("JCHENG_AGX_CONTROL_ENABLED", "1")
    monkeypatch.setattr(AgxWorkbenchClient, "status", lambda self: {"lease_active": True})
    app = create_router_app(settings=settings, clock=clock, initial_device="rokae.ar5")
    with TestClient(app) as client:
        response = client.post("/api/active-device", json={"device_id": "agilex.piper-x", "confirm": True})
        assert response.status_code == 409
        assert response.json()["error"]["details"]["reason"] == "LEASE_ACTIVE"
