import io
import json

from app.adapters.agx_operator import AgxOperatorClient


def test_direct_operator_read_separates_button_feedback_and_manual_readiness(monkeypatch):
    client = AgxOperatorClient("http://127.0.0.1:18794")
    expected_url = "http://127.0.0.1:18794/api/v1/control/status"
    payload = {"ok": True, "control": {
        "manual_motion_ready": True,
        "native": {
            "ok": True,
            "safety": {"physical_estop_known": False, "physical_estop_active": False},
            "health": {"domains": {"BODY": {"level": "OK"}, "PRIVATE": {"level": "OK"}}},
        },
    }}

    def open_status(url, *, timeout):
        assert url == expected_url
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(client.opener, "open", open_status)
    status = client.status()
    assert status.pop("observed_at").endswith("+00:00")
    assert status == {
        "chassis_configured": None, "chassis_policy_disabled": None, "core_running": None,
        "software_estop": None, "motion_blocked": None,
        "domain_status": {"BODY": {"connected": None, "enabled": None, "fault": None,
                                   "feedback_age_ns": None, "detail": None}},
        "native_available": True,
        "reported_manual_ready": True,
        "physical_estop": None,
        "domains": {"BODY": "OK"},
    }
    payload["control"]["native"]["safety"]["physical_estop_known"] = True
    assert client.status()["physical_estop"] is False
    payload["control"]["native"]["ok"] = False
    assert client.status()["reported_manual_ready"] is None
